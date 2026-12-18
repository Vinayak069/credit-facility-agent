import pytest

from cfa.numbers import contains_number, numbers_in


@pytest.mark.parametrize("text,expected", [
    ("sixty (60) days", 60),
    ("$250,000,000", 250_000_000),
    ("$250 million", 250_000_000),
    ("Two Hundred Fifty Million Dollars", 250_000_000),
    ("twelve and one-half percent", 12.5),
    ("eighty-five percent", 85),
    ("one hundred and twenty months", 120),
    ("six hundred forty", 640),
    ("29.99%", 29.99),
    ("two and one-quarter percent", 2.25),
])
def test_reads_numbers_in_digits_and_words(text, expected):
    assert contains_number(text, expected)


def test_no_false_numbers_from_plain_words():
    assert numbers_in("the Borrower shall deliver financial statements") == []


def test_separate_numbers_are_not_merged():
    nums = numbers_in("within forty-five days; on the fifteenth day")
    assert 45 in nums and 60 not in nums
