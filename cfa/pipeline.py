"""Glue: agreement + tape -> terms -> borrowing base report."""
from __future__ import annotations

import time
from datetime import date

from .agreement import Agreement
from .engine import compute
from .extract_rules import extract as extract_rules
from .tape import parse_tape
from .terms import FIELDS, ExtractedTerm, assemble, coerce


def extract_terms(agreement: Agreement, extractor: str, client=None) -> dict:
    t0 = time.time()
    if extractor == "rules":
        return {"terms": extract_rules(agreement), "trace": [], "notes": "", "error": None,
                "usage": None, "seconds": round(time.time() - t0, 3)}
    if extractor == "agent":
        from .agent import make_client, run_agent

        client = client or make_client()
        res = run_agent(agreement, client)
        return {"terms": res.terms, "trace": res.trace, "notes": res.notes, "error": res.error,
                "usage": {"input_tokens": res.input_tokens, "output_tokens": res.output_tokens,
                          "model": getattr(client, "model", None)},
                "seconds": res.seconds}
    raise ValueError(f"unknown extractor '{extractor}'")


def apply_overrides(terms: dict[str, ExtractedTerm], overrides: dict | None) -> dict[str, ExtractedTerm]:
    """A reviewer's edits win over extracted values and are marked as human-entered."""
    out = dict(terms)
    for field, value in (overrides or {}).items():
        if value is None or value == "":
            out.pop(field, None)
            continue
        out[field] = ExtractedTerm(field=field, value=coerce(field, value), source="human",
                                   grounded=False, issues=["entered by reviewer"])
    return out


def evaluate(tape_text: str, terms: dict[str, ExtractedTerm],
             outstanding_advances: float = 0.0, as_of: date | None = None) -> dict:
    loans = parse_tape(tape_text, as_of=as_of)
    typed, missing = assemble(terms)
    ordered = [terms[f.name].model_dump() if f.name in terms else {"field": f.name, "value": None,
               "grounded": False, "issues": ["not found"], "citation": None, "source": None}
               for f in FIELDS]
    report = compute(loans, typed, outstanding_advances).to_dict() if typed else None
    return {"terms": ordered, "missing": missing, "report": report}


def run(agreement_text: str, tape_text: str, extractor: str = "rules", overrides: dict | None = None,
        outstanding_advances: float = 0.0, as_of: date | None = None, client=None) -> dict:
    agreement = Agreement.parse(agreement_text)
    ex = extract_terms(agreement, extractor, client)
    terms = apply_overrides(ex["terms"], overrides)
    out = evaluate(tape_text, terms, outstanding_advances, as_of)
    out.update({"extractor": extractor, "extracted": {k: v.model_dump() for k, v in ex["terms"].items()}, "trace": ex["trace"], "agent_notes": ex["notes"],
                "agent_error": ex["error"], "usage": ex["usage"], "extract_seconds": ex["seconds"],
                "sections": agreement.outline()})
    return out
