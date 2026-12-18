"""The engine against a 7-loan tape worked out by hand.

Eligible: A, B, C = 30,000.
  D NY excluded (STATE), E FICO 590 < 600, F charged off, G APR 35% > 30%.
Obligor limit 30% x 30,000 = 9,000:
  ob1 has 20,000 -> excess 11,000; ob2 has 10,000 -> excess 1,000. Total 12,000.
State limit 50% x 30,000 = 15,000, on balances after obligor excess:
  CA = 20,000 x (1 - 11,000/20,000) = 9,000; TX = 10,000 x 0.9 = 9,000. No excess.
Borrowing base = 80% x (30,000 - 12,000) = 14,400.
With 20,000 drawn: availability 0, deficiency 5,600.
Pool = 49,000 (eligible 30,000 + ineligible 19,000).
Delinquency ratio = C 10,000 / 47,000 not charged off = 21.28% > 10% -> fail.
WA FICO = (700 + 700 + 640) / 3 = 680 >= 650 -> pass.
"""
from datetime import date

import pytest

from cfa.engine import compute
from cfa.tape import parse_tape
from helpers import SMALL_TAPE, tape, terms


@pytest.fixture
def report():
    return compute(parse_tape(SMALL_TAPE, as_of=date(2026, 1, 1)), terms(), outstanding_advances=20_000)


def test_eligibility_and_reasons(report):
    by_id = {l.loan_id: l for l in report.loans}
    assert [l for l in by_id if by_id[l].eligible] == ["A", "B", "C"]
    assert by_id["D"].reasons == ["STATE"]
    assert by_id["E"].reasons == ["FICO"]
    assert by_id["F"].reasons == ["CHARGED_OFF", "DPD"]  # every failing reason is listed
    assert by_id["G"].reasons == ["APR"]


def test_waterfall(report):
    assert report.eligible_balance == pytest.approx(30_000)
    assert report.pool_balance == pytest.approx(49_000)
    assert report.eligible_balance + report.ineligible_balance == pytest.approx(report.pool_balance)
    assert report.ineligible_by_reason == pytest.approx({"STATE": 5000, "FICO": 8000, "CHARGED_OFF": 2000, "APR": 4000})
    ex = {(e.kind, e.key): e.excess for e in report.excess_concentrations}
    assert ex == pytest.approx({("obligor", "ob1"): 11_000, ("obligor", "ob2"): 1_000})
    assert report.borrowing_base == pytest.approx(14_400)
    assert report.availability == 0
    assert report.borrowing_base_deficiency == pytest.approx(5_600)


def test_covenants(report):
    dq, fico = report.covenants
    assert dq.value == pytest.approx(10_000 / 47_000)
    assert not dq.passed
    assert fico.value == pytest.approx(680)
    assert fico.passed


def test_facility_limit_caps_availability():
    rep = compute(parse_tape(SMALL_TAPE, as_of=date(2026, 1, 1)), terms(facility_limit=10_000))
    assert rep.borrowing_base == pytest.approx(14_400)
    assert rep.availability == pytest.approx(10_000)


def test_state_concentration_after_obligor_excess():
    t = tape([f"L{i},o{i},CA,2025-01-01,10000,10000,0.1,36,700,0,current" for i in range(6)]
             + [f"M{i},p{i},TX,2025-01-01,10000,10000,0.1,36,700,0,current" for i in range(4)])
    rep = compute(parse_tape(t, as_of=date(2026, 1, 1)), terms(max_state_concentration=0.40, max_obligor_concentration=0.5))
    # E = 100,000; CA 60,000 vs limit 40,000 -> 20,000 excess
    assert [(e.kind, e.key, round(e.excess)) for e in rep.excess_concentrations] == [("state", "CA", 20_000)]
    assert rep.borrowing_base == pytest.approx(0.8 * 80_000)


def test_data_quality_rows_are_ineligible_and_outside_the_pool():
    t = tape(["A,ob1,CA,2025-01-01,20000,10000,0.15,36,700,0,current",
              "B,ob2,ZZ,2025-01-01,20000,10000,0.15,36,700,0,current"])
    rep = compute(parse_tape(t, as_of=date(2026, 1, 1)), terms())
    assert rep.counts["data_quality_flagged"] == 1
    assert rep.pool_balance == pytest.approx(10_000)
    assert rep.dq_flagged_balance == pytest.approx(10_000)
