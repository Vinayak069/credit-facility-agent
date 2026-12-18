"""Deterministic borrowing-base and covenant engine.

No language model touches these numbers. Given typed FacilityTerms and a loan
tape it produces:
  - per-loan eligibility with every reason a loan fails (not just the first),
  - excess concentration amounts by obligor and by state,
  - the borrowing base waterfall and availability,
  - covenant tests with pass/fail.

Conventions (stated in the README, because agreements differ):
  * Concentration limits are measured against the Eligible Pool Balance before
    any concentration deduction. Obligor excess is removed first; state excess
    is measured on balances after obligor excess. Nothing is double counted.
  * Pool balance = outstanding principal of every row that passed tape
    validation; Eligible + Ineligible = Pool. Rows that failed validation are
    reported separately (their numbers cannot be trusted).
  * Delinquency Ratio = outstanding balance of loans at or beyond the covenant
    DPD threshold / outstanding balance of all loans that are not charged off
    or paid off. Rows with data-quality issues are left out of both sides and
    counted separately.
  * Weighted-average FICO is weighted by outstanding principal over the
    Eligible Pool.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, field

from .tape import Loan
from .terms import FacilityTerms

REASONS = {
    "DATA_QUALITY": "Row failed tape validation",
    "CHARGED_OFF": "Charged off",
    "PAID_OFF": "Paid off or zero balance",
    "DPD": "Days past due above the eligibility limit",
    "FICO": "FICO below the minimum",
    "TERM": "Original term above the maximum",
    "APR": "APR above the maximum",
    "PRINCIPAL": "Original principal above the maximum",
    "STATE": "Obligor in an excluded state",
}


@dataclass
class LoanResult:
    loan_id: str
    obligor_id: str
    state: str
    outstanding_principal: float
    eligible: bool
    reasons: list[str] = field(default_factory=list)
    detail: list[str] = field(default_factory=list)


@dataclass
class Excess:
    kind: str  # "obligor" or "state"
    key: str
    balance: float
    limit: float
    excess: float


@dataclass
class Covenant:
    name: str
    value: float
    threshold: float
    direction: str  # "max" or "min"
    passed: bool


@dataclass
class Report:
    pool_balance: float
    dq_flagged_balance: float
    eligible_balance: float
    ineligible_balance: float
    ineligible_by_reason: dict[str, float]
    excess_concentrations: list[Excess]
    total_excess: float
    adjusted_eligible_balance: float
    advance_rate: float
    borrowing_base: float
    facility_limit: float
    outstanding_advances: float
    availability: float
    borrowing_base_deficiency: float
    covenants: list[Covenant]
    loans: list[LoanResult]
    counts: dict[str, int]

    def to_dict(self) -> dict:
        return asdict(self)


def check_loan(loan: Loan, t: FacilityTerms) -> LoanResult:
    r = LoanResult(loan.loan_id, loan.obligor_id, loan.state, loan.outstanding_principal, True)

    def fail(code: str, msg: str):
        r.reasons.append(code)
        r.detail.append(msg)

    if loan.dq_issues:
        fail("DATA_QUALITY", "; ".join(loan.dq_issues))
    if loan.status == "charged_off":
        fail("CHARGED_OFF", "status charged_off")
    if loan.status == "paid_off" or loan.outstanding_principal <= 0:
        fail("PAID_OFF", "paid off or zero balance")
    if loan.days_past_due > t.max_days_past_due:
        fail("DPD", f"{loan.days_past_due} DPD > {t.max_days_past_due}")
    if loan.fico < t.min_fico:
        fail("FICO", f"FICO {loan.fico} < {t.min_fico}")
    if loan.original_term_months > t.max_term_months:
        fail("TERM", f"term {loan.original_term_months} > {t.max_term_months} months")
    if loan.apr > t.max_apr + 1e-12:
        fail("APR", f"APR {loan.apr:.2%} > {t.max_apr:.2%}")
    if loan.original_principal > t.max_original_principal + 1e-9:
        fail("PRINCIPAL", f"original principal {loan.original_principal:,.2f} > {t.max_original_principal:,.2f}")
    if loan.state in t.excluded_states:
        fail("STATE", f"state {loan.state} excluded")
    r.eligible = not r.reasons
    return r


def compute(loans: list[Loan], t: FacilityTerms, outstanding_advances: float = 0.0) -> Report:
    results = [check_loan(l, t) for l in loans]

    clean = [(r, l) for r, l in zip(results, loans) if not l.dq_issues]
    live = [(r, l) for r, l in clean if l.status not in ("charged_off", "paid_off")]
    pool_balance = sum(l.outstanding_principal for _, l in clean if l.outstanding_principal > 0)
    live_balance = sum(l.outstanding_principal for _, l in live)
    dq_flagged_balance = sum(l.outstanding_principal for l in loans if l.dq_issues)

    eligible = [(r, l) for r, l in zip(results, loans) if r.eligible]
    E = sum(l.outstanding_principal for _, l in eligible)

    # Ineligible balance attributed to the first reason only, so the buckets add up.
    by_reason: dict[str, float] = defaultdict(float)
    for r, l in zip(results, loans):
        if not r.eligible and l.outstanding_principal > 0 and not l.dq_issues:
            by_reason[r.reasons[0]] += l.outstanding_principal
    ineligible_balance = sum(by_reason.values())

    # Obligor concentration, measured against E.
    excesses: list[Excess] = []
    obligor_bal: dict[str, float] = defaultdict(float)
    for _, l in eligible:
        obligor_bal[l.obligor_id] += l.outstanding_principal
    obligor_limit = t.max_obligor_concentration * E
    obligor_excess: dict[str, float] = {}
    for ob, bal in sorted(obligor_bal.items()):
        ex = bal - obligor_limit
        if ex > 0.005:
            obligor_excess[ob] = ex
            excesses.append(Excess("obligor", ob, bal, obligor_limit, ex))

    # State concentration on balances after obligor excess, pro rata within each obligor.
    state_bal: dict[str, float] = defaultdict(float)
    for _, l in eligible:
        share = 1.0
        if l.obligor_id in obligor_excess:
            share = 1 - obligor_excess[l.obligor_id] / obligor_bal[l.obligor_id]
        state_bal[l.state] += l.outstanding_principal * share
    state_limit = t.max_state_concentration * E
    for st, bal in sorted(state_bal.items()):
        ex = bal - state_limit
        if ex > 0.005:
            excesses.append(Excess("state", st, bal, state_limit, ex))

    total_excess = sum(e.excess for e in excesses)
    adjusted = E - total_excess
    bb = t.advance_rate * adjusted
    cap = min(t.facility_limit, bb)
    availability = max(0.0, cap - outstanding_advances)
    deficiency = max(0.0, outstanding_advances - cap)

    dq_bal = sum(l.outstanding_principal for _, l in live if l.days_past_due >= t.dq_dpd_threshold)
    dq_ratio = dq_bal / live_balance if live_balance else 0.0
    wa_fico = (sum(l.fico * l.outstanding_principal for _, l in eligible) / E) if E else 0.0
    covenants = [
        Covenant("Delinquency Ratio", dq_ratio, t.max_delinquency_ratio, "max", dq_ratio <= t.max_delinquency_ratio),
        Covenant("Weighted Average FICO", wa_fico, t.min_wa_fico, "min", wa_fico >= t.min_wa_fico),
    ]

    counts = {
        "loans": len(loans),
        "eligible": len(eligible),
        "ineligible": len(loans) - len(eligible),
        "data_quality_flagged": sum(1 for l in loans if l.dq_issues),
    }
    return Report(
        pool_balance=pool_balance, dq_flagged_balance=dq_flagged_balance, eligible_balance=E, ineligible_balance=ineligible_balance,
        ineligible_by_reason=dict(by_reason), excess_concentrations=excesses,
        total_excess=total_excess, adjusted_eligible_balance=adjusted,
        advance_rate=t.advance_rate, borrowing_base=bb, facility_limit=t.facility_limit,
        outstanding_advances=outstanding_advances, availability=availability,
        borrowing_base_deficiency=deficiency, covenants=covenants, loans=results, counts=counts,
    )
