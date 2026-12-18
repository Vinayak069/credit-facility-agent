"""Facility terms: the structured fields we pull out of a credit agreement.

Every field has a kind that decides how it is parsed and checked:
  money    -> US dollars, float
  percent  -> stored as a fraction (85% -> 0.85)
  integer  -> whole number (days, months, FICO points)
  states   -> list of two-letter US state codes
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field

Kind = Literal["money", "percent", "integer", "states"]


@dataclass(frozen=True)
class FieldSpec:
    name: str
    kind: Kind
    description: str


FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("facility_limit", "money", "Maximum Facility Amount / commitment in USD"),
    FieldSpec("advance_rate", "percent", "Advance Rate applied to the eligible pool"),
    FieldSpec("max_days_past_due", "integer", "A receivable is ineligible if more than this many days past due"),
    FieldSpec("min_fico", "integer", "Minimum obligor FICO score at origination for eligibility"),
    FieldSpec("max_term_months", "integer", "Maximum original term in months for eligibility"),
    FieldSpec("max_apr", "percent", "Maximum annual percentage rate for eligibility"),
    FieldSpec("max_original_principal", "money", "Maximum original principal balance of a single receivable"),
    FieldSpec("excluded_states", "states", "Obligor states whose receivables are ineligible"),
    FieldSpec("max_obligor_concentration", "percent", "Max share of the Eligible Pool Balance owed by one obligor"),
    FieldSpec("max_state_concentration", "percent", "Max share of the Eligible Pool Balance from one state"),
    FieldSpec("dq_dpd_threshold", "integer", "Days past due at which a receivable counts as delinquent for the covenant"),
    FieldSpec("max_delinquency_ratio", "percent", "Delinquency Ratio covenant: maximum delinquent share of the pool"),
    FieldSpec("min_wa_fico", "integer", "Minimum weighted-average FICO of the Eligible Pool"),
)

FIELD_BY_NAME = {f.name: f for f in FIELDS}


class Citation(BaseModel):
    section_id: str = Field(description="Section the quote comes from, e.g. '1.01' or 'Schedule I'")
    quote: str = Field(description="Verbatim text from the agreement that states the value")


class ExtractedTerm(BaseModel):
    field: str
    value: Any
    citation: Citation | None = None
    grounded: bool = False
    needs_review: bool = False
    issues: list[str] = []
    source: Literal["rules", "agent", "human"] = "rules"


class FacilityTerms(BaseModel):
    """Fully typed terms used by the engine. Built from ExtractedTerm records."""

    facility_limit: float
    advance_rate: float
    max_days_past_due: int
    min_fico: int
    max_term_months: int
    max_apr: float
    max_original_principal: float
    excluded_states: list[str] = []
    max_obligor_concentration: float
    max_state_concentration: float
    dq_dpd_threshold: int
    max_delinquency_ratio: float
    min_wa_fico: int


def coerce(field: str, value: Any) -> Any:
    """Coerce a raw value into the field's type. Raises ValueError with a readable message."""
    spec = FIELD_BY_NAME.get(field)
    if spec is None:
        raise ValueError(f"unknown field '{field}'")
    if spec.kind == "states":
        if isinstance(value, str):
            value = [v.strip() for v in value.replace(";", ",").split(",") if v.strip()]
        if not isinstance(value, list):
            raise ValueError("excluded_states must be a list of two-letter codes")
        out = []
        for v in value:
            code = str(v).strip().upper()
            if len(code) != 2 or not code.isalpha():
                raise ValueError(f"'{v}' is not a two-letter state code")
            out.append(code)
        return sorted(set(out))
    try:
        num = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a number, got {value!r}") from None
    if spec.kind == "integer":
        if num != int(num):
            raise ValueError(f"{field} must be a whole number, got {value!r}")
        return int(num)
    if spec.kind == "percent":
        if not 0 < num <= 1:
            raise ValueError(f"{field} is a fraction between 0 and 1 (85% -> 0.85), got {value!r}")
        return num
    if num <= 0:
        raise ValueError(f"{field} must be positive, got {value!r}")
    return num


def assemble(terms: dict[str, ExtractedTerm]) -> tuple[FacilityTerms | None, list[str]]:
    """Build FacilityTerms if every required field is present. Returns (terms, missing_fields)."""
    missing = [f.name for f in FIELDS if f.name not in terms and f.kind != "states"]
    if missing:
        return None, missing
    data = {name: t.value for name, t in terms.items() if name in FIELD_BY_NAME}
    data.setdefault("excluded_states", [])
    return FacilityTerms(**data), []
