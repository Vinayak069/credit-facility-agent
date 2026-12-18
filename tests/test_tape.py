from datetime import date

import pytest

from cfa.tape import TapeError, parse_tape
from helpers import tape


def test_missing_columns_is_an_error():
    with pytest.raises(TapeError, match="missing columns"):
        parse_tape("loan_id,state\nA,CA\n")


def test_empty_tape_is_an_error():
    with pytest.raises(TapeError):
        parse_tape("")


def test_flags_each_defect():
    t = tape([
        "A,o,CA,2025-01-01,1000,2000,0.1,36,700,0,current",      # outstanding > original
        "B,o,CA,2030-01-01,1000,500,0.1,36,700,0,current",       # future date
        "C,o,CA,2025-01-01,1000,500,,36,700,0,current",          # missing apr
        "C,o,CA,2025-01-01,1000,500,0.1,36,9999,0,current",      # duplicate id + bad fico
        "E,o,QQ,2025-01-01,1000,500,0.1,36,700,0,bogus",         # bad state + status
    ])
    loans = parse_tape(t, as_of=date(2026, 1, 1))
    issues = [" | ".join(l.dq_issues) for l in loans]
    assert "exceeds original" in issues[0]
    assert "future" in issues[1]
    assert "apr missing" in issues[2]
    assert "duplicate" in issues[3] and "fico out of range" in issues[3]
    assert "state" in issues[4] and "status" in issues[4]


def test_apr_given_as_percent_is_converted():
    loans = parse_tape(tape(["A,o,CA,2025-01-01,1000,500,24.99,36,700,0,current"]), as_of=date(2026, 1, 1))
    assert loans[0].apr == pytest.approx(0.2499)
    assert loans[0].dq_issues == []
