"""Synthetic credit agreements and loan tapes for tests, evals and the demo.

Everything here is generated. No real agreement, lender or borrower data is used.

Agreements are written in three drafting styles so the extractor is tested on
more than one way of saying the same thing:
  plain  - modern drafting, digits only ("85%", "$150,000,000")
  formal - words with digits in brackets ("eighty-five percent (85%)")
  hard   - words only in places, full state names, a step-down advance rate,
           and decoy numbers (reporting deadlines, a trigger-event rate) that
           sit next to the real terms
"""
from __future__ import annotations

import csv
import io
import random
from datetime import date, timedelta

from .grounding import STATE_NAMES

ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
        "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
        "eighteen", "nineteen"]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def words(n: float) -> str:
    """Spell out a non-negative number below 1e12; supports a trailing .5 or .25 as 'and one-half'."""
    whole = int(n)
    frac = round(n - whole, 4)
    parts = []

    def below_1000(x: int) -> str:
        out = []
        if x >= 100:
            out.append(ONES[x // 100] + " hundred")
            x %= 100
        if x >= 20:
            out.append(TENS[x // 10] + ("-" + ONES[x % 10] if x % 10 else ""))
        elif x or not out:
            out.append(ONES[x])
        return " ".join(out)

    for scale, name in ((1_000_000_000, "billion"), (1_000_000, "million"), (1_000, "thousand")):
        if whole >= scale:
            parts.append(below_1000(whole // scale) + " " + name)
            whole %= scale
    if whole or not parts:
        parts.append(below_1000(whole))
    text = " ".join(parts)
    if frac == 0.5:
        text += " and one-half"
    elif frac == 0.25:
        text += " and one-quarter"
    elif frac:
        raise ValueError(f"cannot spell fraction {frac}")
    return text


def pct_digits(f: float) -> str:
    s = f"{f * 100:.2f}".rstrip("0").rstrip(".")
    return s + "%"


def pct_words(f: float) -> str:
    v = round(f * 100, 4)
    if v != int(v) and round(v - int(v), 4) not in (0.5, 0.25):
        return pct_digits(f)
    return f"{words(v)} percent ({pct_digits(f)})"


def pct_words_only(f: float) -> str:
    v = round(f * 100, 4)
    if v != int(v) and round(v - int(v), 4) not in (0.5, 0.25):
        return pct_digits(f)
    return f"{words(v)} percent"


def money_words(x: float) -> str:
    return f"{words(x).title()} Dollars (${x:,.0f})"


def random_terms(rng: random.Random) -> dict:
    max_dpd = rng.choice([30, 60, 90])
    dq_thr = rng.choice([t for t in (30, 60, 90) if t != max_dpd])
    min_fico = rng.choice([580, 600, 620, 640, 660])
    states = sorted(rng.sample(["NY", "IL", "VT", "WV", "MN", "CO", "MD", "NJ", "AR"], rng.choice([0, 1, 2, 3])))
    return {
        "facility_limit": float(rng.choice([50, 75, 100, 150, 200, 250]) * 1_000_000),
        "advance_rate": rng.choice([0.80, 0.825, 0.85, 0.875, 0.90]),
        "max_days_past_due": max_dpd,
        "min_fico": min_fico,
        "max_term_months": rng.choice([36, 48, 60, 72]),
        "max_apr": rng.choice([0.25, 0.2999, 0.30, 0.36]),
        "max_original_principal": float(rng.choice([25_000, 35_000, 40_000, 50_000])),
        "excluded_states": states,
        "max_obligor_concentration": rng.choice([0.01, 0.015, 0.02, 0.025]),
        "max_state_concentration": rng.choice([0.15, 0.20, 0.25]),
        "dq_dpd_threshold": dq_thr,
        "max_delinquency_ratio": rng.choice([0.05, 0.06, 0.075, 0.08]),
        "min_wa_fico": min_fico + rng.choice([40, 60, 80]),
    }


def _states_text(codes: list[str], full: bool) -> str:
    if not codes:
        return ""
    names = [f"the State of {STATE_NAMES[c]}" if full else c for c in codes]
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " or " + names[-1]


def agreement_text(t: dict, style: str, name: str) -> str:
    plain = style == "plain"
    hard = style == "hard"
    P = pct_digits if plain else (pct_words_only if hard else pct_words)
    M = (lambda x: f"${x:,.0f}") if plain else money_words

    def N(n: int) -> str:
        if plain:
            return str(n)
        if hard:
            return words(n)
        return f"{words(n)} ({n})"

    excl = ""
    if t["excluded_states"]:
        excl = (f"\n(h) the Obligor thereof is not a resident of "
                f"{_states_text(t['excluded_states'], full=hard)};")

    if hard:
        adv_def = ("\"Advance Rate\" means the percentage set forth opposite the heading "
                   "\"Advance Rate\" in Schedule I.")
        schedule_adv = (f"Advance Rate: during the continuance of a Trigger Event, "
                        f"{pct_digits(round(t['advance_rate'] - 0.10, 4))}; at all other times, "
                        f"{P(t['advance_rate'])}.")
    else:
        adv_def = f"\"Advance Rate\" means {P(t['advance_rate'])}."
        schedule_adv = ""

    dq_carveout = (" (other than a Receivable that is fewer than five days past due solely as a result "
                   "of a payment processing delay)") if hard else ""

    return f"""LOAN AND SECURITY AGREEMENT

dated as of March 3, 2026, among {name} FUNDING I, LLC, as Borrower, the Lenders party hereto, and SYNTHETIC CAPITAL AGENT, LLC, as Administrative Agent.

THIS IS A SYNTHETIC DOCUMENT GENERATED FOR SOFTWARE TESTING. IT DESCRIBES NO REAL TRANSACTION.

Section 1.01 Definitions.

{adv_def}

"Borrowing Base" means, as of any date of determination, the product of (a) the Advance Rate and (b) the Eligible Pool Balance minus the Excess Concentration Amount.

"Delinquent Receivable" means any Receivable{dq_carveout} as to which any payment, or part thereof, remains unpaid for {N(t['dq_dpd_threshold'])} or more days from the original due date for such payment.

"Eligible Pool Balance" means the aggregate Outstanding Principal Balance of all Eligible Receivables.

"Eligible Receivable" means a Receivable that satisfies each of the following criteria:
(a) no payment thereunder is more than {N(t['max_days_past_due'])} days past due;
(b) the Obligor had a FICO score of not less than {N(t['min_fico'])} at origination;
(c) it has an original term to maturity of not more than {N(t['max_term_months'])} months;
(d) it bears an annual percentage rate not exceeding {P(t['max_apr'])};
(e) its original principal balance does not exceed {M(t['max_original_principal'])};
(f) it has not been charged off by the Servicer in accordance with the Credit and Collection Policy;
(g) it is denominated and payable in Dollars;{excl}

"Excess Concentration Amount" means the sum of the amounts by which the Eligible Receivables exceed the concentration limits set forth in Schedule I.

"Maximum Facility Amount" means {M(t['facility_limit'])}, as such amount may be reduced pursuant to Section 2.04.

Section 2.04 Reduction of Commitments.

The Borrower may, upon not less than {N(5)} Business Days' notice to the Administrative Agent, reduce the Commitments in a minimum amount of {M(5_000_000)}.

Section 5.01 Reporting.

The Borrower shall deliver (a) within {N(120)} days after the end of each fiscal year, audited financial statements; (b) within {N(45)} days after the end of each fiscal quarter, unaudited financial statements; and (c) on or before the {'15th' if plain else 'fifteenth'} day of each calendar month, a Borrowing Base Certificate.

Section 7.01 Financial Covenants.

The Borrower shall not permit:
(a) the Delinquency Ratio, being the Outstanding Principal Balance of all Delinquent Receivables divided by the Outstanding Principal Balance of all Receivables that have not been charged off, to exceed {P(t['max_delinquency_ratio'])} as of the last day of any calendar month; or
(b) the weighted average FICO score of the Eligible Receivables to be less than {N(t['min_wa_fico'])} as of any date of determination.

SCHEDULE I - CONCENTRATION LIMITS

{schedule_adv}

Single Obligor: the aggregate Outstanding Principal Balance of Eligible Receivables owed by any single Obligor shall not exceed {P(t['max_obligor_concentration'])} of the Eligible Pool Balance.

Single State: the aggregate Outstanding Principal Balance of Eligible Receivables owed by Obligors resident in any single State shall not exceed {P(t['max_state_concentration'])} of the Eligible Pool Balance.
"""


STATE_WEIGHTS = {"CA": 24, "TX": 14, "FL": 11, "NY": 8, "IL": 6, "PA": 5, "OH": 4, "GA": 4,
                 "NC": 4, "MI": 3, "NJ": 3, "VA": 3, "WA": 3, "AZ": 3, "CO": 2, "MN": 2,
                 "MD": 2, "WV": 1, "VT": 1, "AR": 1}


def loan_tape(rng: random.Random, n: int = 3000, as_of: date = date(2026, 11, 30)) -> str:
    states = list(STATE_WEIGHTS)
    weights = list(STATE_WEIGHTS.values())
    big_obligors = [f"OB-{90000 + i}" for i in range(4)]
    rows = []
    for i in range(n):
        if i < 240:  # a few obligors with many loans, to trigger obligor concentration
            obligor = big_obligors[i % 4]
        else:
            obligor = f"OB-{i:05d}"
        term = rng.choice([24, 36, 36, 36, 48, 48, 48, 60, 60, 72, 84])
        orig_p = round(rng.uniform(2_000, 22_000) if rng.random() < 0.9 else rng.uniform(22_000, 60_000), 2)
        age = rng.randint(1, min(term, 30))
        out_p = round(max(0.0, orig_p * (1 - age / term) * rng.uniform(0.95, 1.0)), 2)
        r = rng.random()
        dpd = 0 if r < 0.93 else rng.choice([5, 10, 15, 31, 45, 61, 75, 91, 120])
        status = "current" if dpd == 0 else "delinquent"
        if rng.random() < 0.02:
            status, dpd = "charged_off", rng.choice([121, 150, 180])
        if rng.random() < 0.01:
            status, out_p = "paid_off", 0.0
        rows.append({
            "loan_id": f"L{100000 + i}",
            "obligor_id": obligor,
            "state": rng.choices(states, weights)[0],
            "origination_date": (as_of - timedelta(days=30 * age)).isoformat(),
            "original_principal": f"{orig_p:.2f}",
            "outstanding_principal": f"{out_p:.2f}",
            "apr": f"{rng.uniform(0.07, 0.24) if rng.random() < 0.9 else rng.uniform(0.24, 0.40):.4f}",
            "original_term_months": term,
            "fico": int(min(850, max(520, rng.gauss(705, 50)))),
            "days_past_due": dpd,
            "status": status,
        })
    # data-quality defects a real tape tends to have
    rows[17]["state"] = "XX"
    rows[230]["outstanding_principal"] = str(float(rows[230]["original_principal"]) * 1.4)
    rows[455]["fico"] = "9999"
    rows[801]["origination_date"] = "2031-01-01"
    rows[1203]["loan_id"] = rows[1202]["loan_id"]
    rows[1999]["apr"] = ""

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()
