"""Load and validate a loan tape (one row per receivable).

Required columns:
  loan_id, obligor_id, state, origination_date, original_principal,
  outstanding_principal, apr, original_term_months, fico, days_past_due, status

apr is a fraction (0.2499) or a percent (24.99); values above 1 are read as percent.
status is one of: current, delinquent, charged_off, paid_off.

Rows with data-quality problems are kept but flagged, so the engine can mark
them ineligible with a DATA_QUALITY reason instead of silently dropping them.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date

from .grounding import STATE_NAMES

REQUIRED = [
    "loan_id", "obligor_id", "state", "origination_date", "original_principal",
    "outstanding_principal", "apr", "original_term_months", "fico", "days_past_due", "status",
]
STATUSES = {"current", "delinquent", "charged_off", "paid_off"}


@dataclass
class Loan:
    loan_id: str
    obligor_id: str
    state: str
    origination_date: date | None
    original_principal: float
    outstanding_principal: float
    apr: float
    original_term_months: int
    fico: int
    days_past_due: int
    status: str
    dq_issues: list[str] = field(default_factory=list)


class TapeError(ValueError):
    """The tape cannot be read at all (missing columns, empty file)."""


def _num(row: dict, key: str, issues: list[str], cast=float):
    raw = (row.get(key) or "").strip().replace(",", "").replace("$", "")
    if raw == "":
        issues.append(f"{key} missing")
        return cast(0)
    try:
        return cast(float(raw))
    except ValueError:
        issues.append(f"{key} not a number: {raw!r}")
        return cast(0)


def parse_tape(text: str, as_of: date | None = None) -> list[Loan]:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if reader.fieldnames is None:
        raise TapeError("tape is empty")
    cols = {c.strip() for c in reader.fieldnames}
    missing = [c for c in REQUIRED if c not in cols]
    if missing:
        raise TapeError(f"tape is missing columns: {', '.join(missing)}")

    as_of = as_of or date.today()
    loans: list[Loan] = []
    seen: dict[str, int] = {}
    for row in reader:
        row = {k.strip(): v for k, v in row.items() if k}
        issues: list[str] = []
        loan_id = (row.get("loan_id") or "").strip()
        if not loan_id:
            issues.append("loan_id missing")
        state = (row.get("state") or "").strip().upper()
        if state not in STATE_NAMES:
            issues.append(f"state not a US state code: {state!r}")
        status = (row.get("status") or "").strip().lower()
        if status not in STATUSES:
            issues.append(f"status not recognised: {status!r}")
        try:
            orig = date.fromisoformat((row.get("origination_date") or "").strip())
            if orig > as_of:
                issues.append("origination_date is in the future")
        except ValueError:
            orig = None
            issues.append("origination_date not an ISO date")

        orig_p = _num(row, "original_principal", issues)
        out_p = _num(row, "outstanding_principal", issues)
        apr = _num(row, "apr", issues)
        if apr > 1:
            apr /= 100
        term = _num(row, "original_term_months", issues, int)
        fico = _num(row, "fico", issues, int)
        dpd = _num(row, "days_past_due", issues, int)

        if out_p < 0 or orig_p < 0:
            issues.append("negative principal")
        if out_p > orig_p + 0.005:
            issues.append("outstanding_principal exceeds original_principal")
        if fico and not 300 <= fico <= 850:
            issues.append(f"fico out of range: {fico}")
        if dpd < 0:
            issues.append("days_past_due negative")

        if loan_id in seen:
            issues.append(f"duplicate loan_id (first seen on row {seen[loan_id]})")
        else:
            seen[loan_id] = len(loans) + 2  # +2: header row and 1-based

        loans.append(Loan(
            loan_id=loan_id, obligor_id=(row.get("obligor_id") or "").strip(), state=state,
            origination_date=orig, original_principal=orig_p, outstanding_principal=out_p,
            apr=apr, original_term_months=term, fico=fico, days_past_due=dpd, status=status,
            dq_issues=issues,
        ))
    if not loans:
        raise TapeError("tape has a header but no rows")
    return loans
