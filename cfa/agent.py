"""Tool-using extraction agent.

The model reads the agreement only through tools (outline, read a section,
keyword search) and reports each term through `record_term`, which runs the
same type check and grounding check as the rule extractor. A term whose quote
is not verbatim in the agreement, or whose value is not in the quote, is
rejected and the error goes back to the model so it can correct itself.

The model never computes the borrowing base. It only turns legal text into
typed, cited fields; the engine does the arithmetic.

The loop is written by hand (not a framework) so that every tool call is
validated before it runs and recorded in a trace the UI shows to a reviewer.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from .agreement import Agreement
from .grounding import ground
from .terms import FIELDS, Citation, ExtractedTerm

DEFAULT_MODEL = os.environ.get("CFA_MODEL", "claude-opus-5-5")
MAX_TURNS = 30

SYSTEM_PROMPT = """You extract facility terms from a credit agreement for a borrowing-base system.

You can only see the agreement through tools. Start with list_sections, then read the sections that \
define eligibility, the advance rate, concentration limits and financial covenants. Use \
search_agreement when a term is defined somewhere you have not read yet.

Record each field with record_term. Rules:
- quote must be copied verbatim from the agreement: the shortest clause that states the value.
- Percentages are fractions: 85% -> 0.85, two and one-half percent -> 0.025.
- Money is a plain number of US dollars: $150,000,000 -> 150000000.
- excluded_states is a list of two-letter codes, e.g. ["NY", "IL"]. If no state is excluded, do not record it.
- Record the value that applies in the normal course. Ignore values that only apply after a trigger \
event, default or step-down, carve-outs and exceptions, notice periods and reporting deadlines.
- If record_term returns an error, fix the value or the quote and call it again.
- Never guess. If a field is not in the agreement, leave it out and say so when you finish.

When every field you can support is recorded, call finish with a one-paragraph note for the human \
reviewer listing anything ambiguous.

Fields:
""" + "\n".join(f"- {f.name} ({f.kind}): {f.description}" for f in FIELDS)

TOOLS = [
    {
        "name": "list_sections",
        "description": "List the agreement's sections with their ids, titles and lengths.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "read_section",
        "description": "Return the full text of one section, e.g. '1.01' or 'Schedule I'.",
        "input_schema": {
            "type": "object",
            "properties": {"section_id": {"type": "string"}},
            "required": ["section_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "search_agreement",
        "description": "Keyword search over paragraphs. Returns the best matches with their section ids.",
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "record_term",
        "description": ("Record one field with a verbatim supporting quote. The value is type-checked and "
                        "the quote is checked against the agreement; errors are returned for you to fix."),
        "input_schema": {
            "type": "object",
            "properties": {
                "field": {"type": "string", "enum": [f.name for f in FIELDS]},
                "value": {"anyOf": [{"type": "number"}, {"type": "array", "items": {"type": "string"}}]},
                "section_id": {"type": "string"},
                "quote": {"type": "string"},
            },
            "required": ["field", "value", "section_id", "quote"],
            "additionalProperties": False,
        },
    },
    {
        "name": "finish",
        "description": "Call once when done. notes: anything the human reviewer should check.",
        "input_schema": {
            "type": "object",
            "properties": {"notes": {"type": "string"}},
            "required": ["notes"],
            "additionalProperties": False,
        },
    },
]


class LLMClient(Protocol):
    def create(self, *, system: str, messages: list, tools: list) -> Any: ...


class AnthropicClient:
    """Thin wrapper around the Anthropic Messages API."""

    def __init__(self, model: str = DEFAULT_MODEL, effort: str = "high"):
        import anthropic

        self.client = anthropic.Anthropic()
        self.model = model
        self.effort = effort

    def create(self, *, system: str, messages: list, tools: list):
        return self.client.beta.messages.create(
            model=self.model,
            max_tokens=16000,
            system=system,
            tools=tools,
            messages=messages,
            output_config={"effort": self.effort},
            # On a policy decline the API re-runs the request on a fallback model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )


def make_client(backend: str | None = None, model: str | None = None) -> LLMClient:
    """Pick the model backend: 'anthropic' (default) or 'ollama' (local, free)."""
    backend = backend or os.environ.get("CFA_BACKEND", "anthropic")
    if backend == "ollama":
        from .llm_ollama import OllamaClient

        return OllamaClient(model=model) if model else OllamaClient()
    if backend == "anthropic":
        return AnthropicClient(model=model) if model else AnthropicClient()
    raise ValueError(f"unknown backend '{backend}' (use 'anthropic' or 'ollama')")


@dataclass
class AgentResult:
    terms: dict[str, ExtractedTerm]
    trace: list[dict] = field(default_factory=list)
    notes: str = ""
    finished: bool = False
    error: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0


def _run_tool(agreement: Agreement, name: str, args: dict, result: AgentResult) -> tuple[str, bool]:
    """Execute one tool call. Returns (content, is_error)."""
    if name == "list_sections":
        return json.dumps(agreement.outline()), False
    if name == "read_section":
        s = agreement.section(str(args.get("section_id", "")))
        if s is None:
            ids = ", ".join(x.id for x in agreement.sections)
            return f"No section '{args.get('section_id')}'. Sections: {ids}", True
        return s.text, False
    if name == "search_agreement":
        hits = agreement.search(str(args.get("query", "")))
        return (json.dumps(hits) if hits else "No matches."), False
    if name == "record_term":
        try:
            term = ground(agreement, args["field"], args["value"],
                          Citation(section_id=str(args["section_id"]), quote=str(args["quote"])),
                          source="agent")
        except (KeyError, ValueError) as e:
            return f"Not recorded: {e}", True
        if not term.grounded:
            return f"Not recorded: {'; '.join(term.issues)}", True
        result.terms[term.field] = term
        note = f" Note: {'; '.join(term.issues)}" if term.issues else ""
        return f"Recorded {term.field} = {term.value}.{note}", False
    if name == "finish":
        result.notes = str(args.get("notes", ""))
        result.finished = True
        return "Done.", False
    return f"Unknown tool '{name}'", True


def run_agent(agreement: Agreement, client: LLMClient, max_turns: int = MAX_TURNS) -> AgentResult:
    result = AgentResult(terms={})
    messages: list = [{"role": "user", "content": "Extract the facility terms from the agreement."}]
    t0 = time.time()
    for turn in range(max_turns):
        response = client.create(system=SYSTEM_PROMPT, messages=messages, tools=TOOLS)
        usage = getattr(response, "usage", None)
        if usage is not None:
            result.input_tokens += getattr(usage, "input_tokens", 0) or 0
            result.output_tokens += getattr(usage, "output_tokens", 0) or 0

        if response.stop_reason == "refusal":
            result.error = "model declined the request"
            break
        messages.append({"role": "assistant", "content": response.content})

        calls = [b for b in response.content if getattr(b, "type", None) == "tool_use"]
        for b in response.content:
            if getattr(b, "type", None) == "text" and b.text.strip():
                result.trace.append({"turn": turn, "kind": "text", "text": b.text})
        if not calls:
            if response.stop_reason == "max_tokens":
                result.error = "response hit max_tokens"
            break

        tool_results = []
        for call in calls:
            args = call.input if isinstance(call.input, dict) else {}
            content, is_error = _run_tool(agreement, call.name, args, result)
            result.trace.append({
                "turn": turn, "kind": "tool", "tool": call.name, "input": args,
                "output": content if len(content) < 600 else content[:600] + " ...",
                "is_error": is_error,
            })
            tool_results.append({"type": "tool_result", "tool_use_id": call.id,
                                 "content": content, "is_error": is_error})
        messages.append({"role": "user", "content": tool_results})
        if result.finished:
            break
    else:
        result.error = f"stopped after {max_turns} turns"
    result.seconds = round(time.time() - t0, 2)
    return result
