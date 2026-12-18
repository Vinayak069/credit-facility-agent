import random

import pytest

from cfa.agreement import Agreement
from cfa.extract_rules import extract
from cfa.synth import agreement_text, random_terms


def _matches(got, want):
    if isinstance(want, float):
        return got is not None and abs(got - want) < 1e-9
    return got == want


@pytest.mark.parametrize("style", ["plain", "formal"])
@pytest.mark.parametrize("seed", range(8))
def test_rules_read_plain_and_formal_drafting(style, seed):
    t = random_terms(random.Random(seed))
    out = extract(Agreement.parse(agreement_text(t, style, "TEST")))
    for field, want in t.items():
        if field == "excluded_states" and not want:
            assert field not in out
            continue
        assert _matches(out[field].value, want), field
        assert out[field].grounded


def test_rules_are_fooled_by_step_down_and_carve_out():
    """Known limits of the baseline: it takes the first number in a matching clause."""
    t = random_terms(random.Random(3))
    out = extract(Agreement.parse(agreement_text(t, "hard", "TEST")))
    assert out["advance_rate"].value == pytest.approx(t["advance_rate"] - 0.10)  # picked the trigger-event rate
    assert out["dq_dpd_threshold"].value == 5  # picked the 5-day processing carve-out
    # Both wrong values are still "grounded": grounding checks the quote, not the meaning.
    assert out["advance_rate"].grounded and out["dq_dpd_threshold"].grounded
