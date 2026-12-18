"""Rule-based baseline extractor.

Finds the first clause that mentions a field's keywords and takes the first
number in it. It is fast, free and deterministic, and it is the baseline the
agent has to beat: it has no idea which number in a clause is the operative
one (e.g. a step-down rate or a reduction amount sitting next to the base
advance rate).
"""
from __future__ import annotations

import re

from .agreement import Agreement
from .grounding import ground, states_named
from .numbers import numbers_in
from .terms import FIELD_BY_NAME, Citation, ExtractedTerm

# field -> list of regexes; a clause must match one of them
PATTERNS: dict[str, list[str]] = {
    "facility_limit": [r'"maximum facility amount" means', r"commitment.*\$"],
    "advance_rate": [r'"advance rate" means', r"advance rate"],
    "max_days_past_due": [r"days past due"],
    "min_fico": [r"fico score of not less than", r"fico.*not less than"],
    "max_term_months": [r"original term.*months"],
    "max_apr": [r"annual percentage rate"],
    "max_original_principal": [r"original principal balance (?:does not|shall not) exceed"],
    "excluded_states": [r"not a resident of"],
    "max_obligor_concentration": [r"single obligor"],
    "max_state_concentration": [r"single state"],
    "dq_dpd_threshold": [r'"delinquent receivable" means'],
    "max_delinquency_ratio": [r"delinquency ratio.*exceed"],
    "min_wa_fico": [r"weighted average fico"],
}

_CLAUSE_SPLIT = re.compile(r"(?<=;)\s+|(?<=\.)\s+(?=[A-Z(\"])")


def clauses(agreement: Agreement):
    for s in agreement.sections:
        for p in s.paragraphs:
            for c in _CLAUSE_SPLIT.split(p):
                c = c.strip()
                if c:
                    yield s.id, c


def _value_from_clause(field: str, clause: str):
    kind = FIELD_BY_NAME[field].kind
    if kind == "states":
        return sorted(states_named(clause)) or None
    nums = numbers_in(clause)
    if kind == "money":
        nums = [n for n in nums if n >= 1000]
    if not nums:
        return None
    return nums[0] / 100 if kind == "percent" else nums[0]


def extract(agreement: Agreement) -> dict[str, ExtractedTerm]:
    all_clauses = list(clauses(agreement))
    out: dict[str, ExtractedTerm] = {}
    for field, pats in PATTERNS.items():
        for pat in pats:
            hit = next(((sid, c) for sid, c in all_clauses
                        if re.search(pat, c, re.I) and _value_from_clause(field, c) is not None), None)
            if hit:
                sid, clause = hit
                try:
                    out[field] = ground(agreement, field, _value_from_clause(field, clause),
                                        Citation(section_id=sid, quote=clause), source="rules")
                except ValueError:
                    continue
                break
    return out
