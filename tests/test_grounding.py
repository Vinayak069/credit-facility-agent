import pytest

from cfa.agreement import Agreement
from cfa.grounding import ground
from cfa.terms import Citation

DOC = """Section 1.01 Definitions.

"Advance Rate" means eighty-five percent (85%).

"Eligible Receivable" means a Receivable that:
(a) is not more than sixty (60) days past due;
(h) the Obligor thereof is not a resident of the State of New York or the State of Vermont;

SCHEDULE I - CONCENTRATION LIMITS

Single Obligor: shall not exceed two and one-half percent of the Eligible Pool Balance.
"""


@pytest.fixture
def doc():
    return Agreement.parse(DOC)


def test_parses_sections(doc):
    assert [s.id for s in doc.sections] == ["1.01", "Schedule I"]


def test_grounded_percent(doc):
    t = ground(doc, "advance_rate", 0.85, Citation(section_id="1.01", quote='"Advance Rate" means eighty-five percent (85%).'))
    assert t.grounded and t.issues == []


def test_words_only_percent(doc):
    t = ground(doc, "max_obligor_concentration", 0.025,
               Citation(section_id="Schedule I", quote="shall not exceed two and one-half percent"))
    assert t.grounded


def test_quote_not_in_document(doc):
    t = ground(doc, "advance_rate", 0.85, Citation(section_id="1.01", quote="Advance Rate means 85%"))
    assert not t.grounded and "not found verbatim" in t.issues[0]


def test_value_not_in_quote(doc):
    t = ground(doc, "advance_rate", 0.80, Citation(section_id="1.01", quote='"Advance Rate" means eighty-five percent (85%).'))
    assert not t.grounded and "does not appear" in t.issues[0]


def test_wrong_section_is_corrected(doc):
    t = ground(doc, "max_days_past_due", 60, Citation(section_id="Schedule I", quote="not more than sixty (60) days past due"))
    assert t.grounded
    assert t.citation.section_id == "1.01"
    assert "citation corrected" in t.issues[0]


def test_states_by_full_name(doc):
    q = "the Obligor thereof is not a resident of the State of New York or the State of Vermont"
    assert ground(doc, "excluded_states", ["NY", "VT"], Citation(section_id="1.01", quote=q)).grounded
    bad = ground(doc, "excluded_states", ["NY", "CA"], Citation(section_id="1.01", quote=q))
    assert not bad.grounded and "CA" in bad.issues[0]


def test_whitespace_differences_are_tolerated(doc):
    t = ground(doc, "max_days_past_due", 60, Citation(section_id="1.01", quote="not   more than\nsixty (60) days"))
    assert t.grounded


def test_bad_type_raises(doc):
    with pytest.raises(ValueError):
        ground(doc, "advance_rate", 85, Citation(section_id="1.01", quote="85%"))


def test_west_virginia_is_not_virginia():
    from cfa.grounding import states_named
    assert states_named("the State of West Virginia") == {"WV"}
    assert states_named("Virginia or West Virginia") == {"VA", "WV"}
    assert states_named("in NY and the State of Vermont") == {"NY", "VT"}


def test_quote_with_two_candidate_numbers_needs_review():
    doc = Agreement.parse('Section 1.01 Definitions.\n\n"Delinquent Receivable" means any Receivable (other than one fewer than five days past due) unpaid for sixty or more days.\n')
    q = "(other than one fewer than five days past due) unpaid for sixty or more days"
    t = ground(doc, "dq_dpd_threshold", 60, Citation(section_id="1.01", quote=q))
    assert t.grounded and t.needs_review and "5" in t.issues[0]
    single = ground(doc, "dq_dpd_threshold", 60, Citation(section_id="1.01", quote="unpaid for sixty or more days"))
    assert single.grounded and not single.needs_review
