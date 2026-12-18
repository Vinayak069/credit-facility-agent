"""The Ollama adapter: format translation, and a full agent run against a fake local server."""
import json
import random
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace as NS

from cfa.agent import TOOLS, run_agent
from cfa.agreement import Agreement
from cfa.llm_ollama import OllamaClient, from_ollama_response, to_ollama_messages, to_ollama_tools
from cfa.synth import agreement_text, random_terms


def test_history_translation():
    history = [
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": [NS(type="text", text="reading"),
                                          NS(type="tool_use", id="c1", name="read_section", input={"section_id": "1.01"})]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c1", "content": "No section", "is_error": True}]},
    ]
    msgs = to_ollama_messages("SYS", history)
    assert msgs[0] == {"role": "system", "content": "SYS"}
    assert msgs[2]["tool_calls"][0]["function"] == {"name": "read_section", "arguments": {"section_id": "1.01"}}
    assert msgs[3] == {"role": "tool", "tool_name": "read_section", "content": "ERROR: No section"}


def test_tools_translation():
    t = to_ollama_tools(TOOLS)
    assert t[0]["type"] == "function" and t[3]["function"]["parameters"]["required"][0] == "field"


def test_response_translation_handles_string_arguments():
    data = {"message": {"content": "", "tool_calls": [
        {"function": {"name": "record_term", "arguments": '{"field": "min_fico", "value": 600}'}}]},
        "done_reason": "stop", "prompt_eval_count": 50, "eval_count": 7}
    r = from_ollama_response(data, [0])
    assert r.stop_reason == "tool_use" and r.content[0].input == {"field": "min_fico", "value": 600}
    assert r.usage.input_tokens == 50
    assert from_ollama_response({"message": {"content": "done"}, "done_reason": "stop"}, [0]).stop_reason == "end_turn"


def test_agent_runs_against_fake_ollama_server():
    t = random_terms(random.Random(3))
    doc = Agreement.parse(agreement_text(t, "plain", "TEST"))
    quote = next(p for s in doc.sections for p in s.paragraphs if p.startswith('"Advance Rate" means'))
    script = [
        {"tool_calls": [{"function": {"name": "list_sections", "arguments": {}}}]},
        {"tool_calls": [{"function": {"name": "record_term", "arguments": {
            "field": "advance_rate", "value": t["advance_rate"], "section_id": "1.01", "quote": quote}}}]},
        {"tool_calls": [{"function": {"name": "finish", "arguments": {"notes": "only one field in this test"}}}]},
    ]
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            seen.append(body)
            reply = {"message": {"role": "assistant", "content": "", **script[len(seen) - 1]},
                     "done_reason": "stop", "prompt_eval_count": 10, "eval_count": 2}
            data = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        res = run_agent(doc, OllamaClient(model="test-model", url=f"http://127.0.0.1:{srv.server_port}"))
    finally:
        srv.shutdown()
    assert res.finished and res.terms["advance_rate"].grounded
    assert seen[0]["options"]["num_ctx"] >= 16384 and seen[0]["model"] == "test-model"
    assert seen[-1]["messages"][-1]["role"] == "tool"  # results go back as tool messages
    assert res.input_tokens == 30
