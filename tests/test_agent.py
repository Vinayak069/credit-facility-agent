"""The agent loop against a scripted fake model (no network, no API key)."""
import random
from types import SimpleNamespace as NS

from cfa.agent import TOOLS, run_agent
from cfa.agreement import Agreement
from cfa.synth import agreement_text, random_terms


def tool(id_, name, **inp):
    return NS(type="tool_use", id=id_, name=name, input=inp)


def msg(*blocks, stop="tool_use"):
    return NS(content=list(blocks), stop_reason=stop, usage=NS(input_tokens=100, output_tokens=20))


class ScriptedClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def create(self, *, system, messages, tools):
        self.calls.append([m for m in messages])
        return self.responses.pop(0)


def _doc():
    t = random_terms(random.Random(3))
    return t, Agreement.parse(agreement_text(t, "hard", "TEST"))


def test_tool_schemas_are_well_formed():
    names = [t["name"] for t in TOOLS]
    assert names == ["list_sections", "read_section", "search_agreement", "record_term", "finish"]
    for t in TOOLS:
        assert t["input_schema"]["type"] == "object"


def test_agent_reads_records_corrects_and_finishes():
    t, doc = _doc()
    client = ScriptedClient([
        msg(NS(type="text", text="Reading the outline."), tool("1", "list_sections")),
        msg(tool("2", "read_section", section_id="Schedule I")),
        # paraphrased quote -> rejected, error goes back to the model
        msg(tool("3", "record_term", field="advance_rate", value=0.85, section_id="Schedule I",
                 quote="Advance Rate is 85 percent")),
        # corrected verbatim quote, plus a parallel call in the same turn
        msg(tool("4", "record_term", field="advance_rate", value=0.85, section_id="Schedule I",
                 quote="at all other times, eighty-five percent"),
            tool("5", "search_agreement", query="Delinquent Receivable")),
        msg(tool("6", "finish", notes="Advance rate steps down after a Trigger Event.")),
    ])
    res = run_agent(doc, client)
    assert res.finished and res.error is None
    assert set(res.terms) == {"advance_rate"}
    assert res.terms["advance_rate"].value == 0.85 and res.terms["advance_rate"].source == "agent"
    errors = [s for s in res.trace if s["kind"] == "tool" and s["is_error"]]
    assert len(errors) == 1 and "not found verbatim" in errors[0]["output"]
    assert res.input_tokens == 500 and res.output_tokens == 100
    # both results of the parallel turn go back in ONE user message
    last_user = client.calls[-1][-1]
    assert last_user["role"] == "user" and len(last_user["content"]) == 2
    assert {b["tool_use_id"] for b in last_user["content"]} == {"4", "5"}


def test_bad_section_and_bad_type_are_reported_not_raised():
    _, doc = _doc()
    client = ScriptedClient([
        msg(tool("1", "read_section", section_id="9.99"),
            tool("2", "record_term", field="min_fico", value="high", section_id="1.01", quote="x"),
            tool("3", "record_term", field="nonsense", value=1, section_id="1.01", quote="x")),
        msg(NS(type="text", text="done"), stop="end_turn"),
    ])
    res = run_agent(doc, client)
    outs = [s["output"] for s in res.trace if s["kind"] == "tool"]
    assert outs[0].startswith("No section") and "must be a number" in outs[1] and "unknown field" in outs[2]
    assert not res.finished and res.terms == {}


def test_refusal_stops_the_loop():
    _, doc = _doc()
    res = run_agent(doc, ScriptedClient([msg(stop="refusal")]))
    assert res.error == "model declined the request"


def test_turn_limit():
    _, doc = _doc()
    client = ScriptedClient([msg(tool(str(i), "list_sections")) for i in range(3)])
    res = run_agent(doc, client, max_turns=3)
    assert res.error == "stopped after 3 turns"
