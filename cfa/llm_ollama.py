"""Run the agent on a local open model through Ollama (free, no API key).

    ollama pull qwen3:8b
    CFA_BACKEND=ollama python evals/run_evals.py --extractor agent --limit 6

The agent loop speaks one message format (content blocks with tool_use and
tool_result). This adapter translates that history into Ollama's /api/chat
format on every call and translates the reply back, so agent.py does not
change between backends.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from types import SimpleNamespace as NS

DEFAULT_MODEL = os.environ.get("CFA_OLLAMA_MODEL", "qwen3:8b")
DEFAULT_URL = os.environ.get("OLLAMA_HOST", "http://localhost:11434")


def _get(obj, key, default=None):
    return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)


def to_ollama_messages(system: str, messages: list) -> list[dict]:
    """Convert block-style history to Ollama chat messages."""
    out = [{"role": "system", "content": system}]
    names: dict[str, str] = {}  # tool_use_id -> tool name, to label results
    for m in messages:
        content = m["content"]
        if isinstance(content, str):
            out.append({"role": m["role"], "content": content})
            continue
        if m["role"] == "assistant":
            text, calls = [], []
            for b in content:
                if _get(b, "type") == "text":
                    text.append(_get(b, "text", ""))
                elif _get(b, "type") == "tool_use":
                    names[_get(b, "id")] = _get(b, "name")
                    calls.append({"type": "function",
                                  "function": {"name": _get(b, "name"), "arguments": _get(b, "input") or {}}})
            msg = {"role": "assistant", "content": "\n".join(text)}
            if calls:
                msg["tool_calls"] = calls
            out.append(msg)
        else:
            for b in content:
                if _get(b, "type") == "tool_result":
                    body = _get(b, "content", "")
                    if _get(b, "is_error"):
                        body = "ERROR: " + body
                    out.append({"role": "tool", "tool_name": names.get(_get(b, "tool_use_id"), ""),
                                "content": body})
                elif _get(b, "type") == "text":
                    out.append({"role": "user", "content": _get(b, "text", "")})
    return out


def to_ollama_tools(tools: list[dict]) -> list[dict]:
    return [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                              "parameters": t["input_schema"]}} for t in tools]


def from_ollama_response(data: dict, call_counter: list[int]) -> NS:
    """Convert an Ollama reply into the block-style response the agent loop reads."""
    msg = data.get("message") or {}
    blocks = []
    if (msg.get("content") or "").strip():
        blocks.append(NS(type="text", text=msg["content"]))
    for call in msg.get("tool_calls") or []:
        fn = call.get("function") or {}
        args = fn.get("arguments") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {}
        call_counter[0] += 1
        blocks.append(NS(type="tool_use", id=f"call_{call_counter[0]}", name=fn.get("name", ""), input=args))
    if any(b.type == "tool_use" for b in blocks):
        stop = "tool_use"
    elif data.get("done_reason") == "length":
        stop = "max_tokens"
    else:
        stop = "end_turn"
    usage = NS(input_tokens=data.get("prompt_eval_count", 0) or 0, output_tokens=data.get("eval_count", 0) or 0)
    return NS(content=blocks, stop_reason=stop, usage=usage)


class OllamaClient:
    def __init__(self, model: str = DEFAULT_MODEL, url: str = DEFAULT_URL, num_ctx: int = 16384,
                 timeout: float = 600):
        self.model = model
        self.url = url.rstrip("/") + "/api/chat"
        self.num_ctx = num_ctx  # Ollama's default context is small and silently truncates
        self.timeout = timeout
        self._calls = [0]
        host = urllib.parse.urlparse(self.url).hostname or ""
        # A local server must not be sent through an HTTP proxy set for the internet.
        handlers = [urllib.request.ProxyHandler({})] if host in ("localhost", "127.0.0.1", "::1") else []
        self._opener = urllib.request.build_opener(*handlers)

    def create(self, *, system: str, messages: list, tools: list) -> NS:
        payload = {
            "model": self.model,
            "messages": to_ollama_messages(system, messages),
            "tools": to_ollama_tools(tools),
            "stream": False,
            "options": {"temperature": 0, "num_ctx": self.num_ctx},
        }
        req = urllib.request.Request(self.url, data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read())
        except urllib.error.URLError as e:
            raise RuntimeError(f"cannot reach Ollama at {self.url} ({e}); is `ollama serve` running?") from e
        return from_ollama_response(data, self._calls)
