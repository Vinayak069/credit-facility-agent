"""Check that an extracted value is backed by a verbatim quote from the agreement.

A grounded term is also flagged `needs_review` when its quote states more
than one candidate number (e.g. a carve-out "fewer than five days" next to the
real "sixty days"), because that is where wrong-but-cited values come from.

A term is "grounded" when:
  1. the quote appears word for word in the agreement (after whitespace and
     quote-mark normalisation),
  2. the cited section exists (if the quote sits in a different section the
     citation is corrected and an issue is noted), and
  3. the value itself can be read off the quote: the number (or, for percents,
     the number x 100) appears in the quote in digits or words; for states,
     each state's code or full name appears in the quote.

Grounding proves the value is *in* the cited text. It does not prove it is the
*right* clause (a model could cite the 60-day covenant threshold as the 90-day
eligibility cutoff). That second kind of error is what the evals measure.
"""
from __future__ import annotations

import re

from .agreement import Agreement, normalize
from .numbers import contains_number, numbers_in
from .terms import FIELD_BY_NAME, Citation, ExtractedTerm, coerce

STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia",
    "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}


def states_named(text: str) -> set[str]:
    """State codes named in text, by full name or two-letter code.

    Longer names are matched first and blanked out, so "West Virginia" is not
    also read as "Virginia" (a bug the eval set caught)."""
    found: set[str] = set()
    for code, name in sorted(STATE_NAMES.items(), key=lambda kv: -len(kv[1])):
        pattern = re.compile(rf"\b{re.escape(name)}\b", re.I)
        if pattern.search(text):
            found.add(code)
            text = pattern.sub(" ", text)
    for code in STATE_NAMES:
        if re.search(rf"\b{code}\b", text):
            found.add(code)
    return found


def ground(agreement: Agreement, field: str, value, citation: Citation | None,
           source: str = "rules") -> ExtractedTerm:
    """Validate one term. Raises ValueError for a bad type; returns an ExtractedTerm whose
    `grounded` flag and `issues` say whether the citation holds up."""
    value = coerce(field, value)
    term = ExtractedTerm(field=field, value=value, citation=citation, source=source)
    if citation is None or not citation.quote.strip():
        term.issues.append("no supporting quote")
        return term

    quote = normalize(citation.quote)
    found_in = agreement.find_quote(quote)
    if found_in is None:
        term.issues.append("quote not found verbatim in the agreement")
        return term
    cited = agreement.section(citation.section_id)
    if cited is None or quote not in normalize(cited.text):
        term.issues.append(f"quote is in section {found_in}, not {citation.section_id}; citation corrected")
        term.citation = Citation(section_id=found_in, quote=citation.quote)

    kind = FIELD_BY_NAME[field].kind
    if kind == "states":
        named = states_named(quote)
        missing = [c for c in value if c not in named]
        if missing:
            term.issues.append(f"states not named in quote: {', '.join(missing)}")
            return term
    else:
        target = value * 100 if kind == "percent" else value
        if not contains_number(quote, target):
            term.issues.append(f"value {target:g} does not appear in the quote")
            return term
        if kind in ("percent", "integer"):
            others = sorted({round(n, 6) for n in numbers_in(quote)
                             if n == int(n) or kind == "percent"} - {round(target, 6)})
            if others:
                term.needs_review = True
                term.issues.append("quote also states " + ", ".join(f"{n:g}" for n in others)
                                   + "; check the right one was taken")

    term.grounded = True
    return term
