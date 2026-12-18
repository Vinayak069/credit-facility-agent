"""Pull every number a legal sentence states, in digits or in words.

Credit agreements write numbers several ways, often twice in one phrase:
  "sixty (60) days", "$250,000,000", "$250 million",
  "Two Hundred Fifty Million Dollars", "twelve and one-half percent (12.5%)".
numbers_in() returns all of them as floats so a cited quote can be checked
against an extracted value.
"""
from __future__ import annotations

import re

UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90,
}
SCALES = {"thousand": 1_000, "million": 1_000_000, "billion": 1_000_000_000}
FRACTIONS = {"half": 0.5, "one-half": 0.5, "quarter": 0.25, "one-quarter": 0.25,
             "three-quarters": 0.75, "one-third": 1 / 3}

_DIGIT_RE = re.compile(r"\$?\s*(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s*(million|billion|thousand)?", re.I)
_WORD_RE = re.compile(r"[a-z]+(?:-[a-z]+)*", re.I)


def _digit_numbers(text: str) -> list[float]:
    out = []
    for m in _DIGIT_RE.finditer(text):
        whole = m.group(1).replace(",", "")
        val = float(whole + (m.group(2) or ""))
        if m.group(3):
            val *= SCALES[m.group(3).lower()]
        out.append(val)
    return out


def _word_numbers(text: str) -> list[float]:
    """Parse runs of number words: 'two hundred fifty million', 'eighty-five',
    'twelve and one-half'."""
    tokens: list[str] = []
    for w in _WORD_RE.findall(text.lower()):
        # split hyphenated tens like 'eighty-five' but keep 'one-half'
        if w in FRACTIONS:
            tokens.append(w)
        elif "-" in w and all(p in UNITS or p in TENS for p in w.split("-")):
            tokens.extend(w.split("-"))
        else:
            tokens.append(w)

    out: list[float] = []
    total = current = 0.0
    in_number = False
    i = 0

    def flush():
        nonlocal total, current, in_number
        if in_number:
            out.append(total + current)
        total = current = 0.0
        in_number = False

    while i < len(tokens):
        t = tokens[i]
        if t in UNITS:
            current += UNITS[t]
            in_number = True
        elif t in TENS:
            current += TENS[t]
            in_number = True
        elif t == "hundred" and in_number:
            current *= 100
        elif t in SCALES and in_number:
            total += current * SCALES[t]
            current = 0.0
        elif t == "and" and in_number and i + 1 < len(tokens):
            nxt = tokens[i + 1]
            if nxt in FRACTIONS:
                current += FRACTIONS[nxt]
                i += 1
            elif nxt == "one" and i + 2 < len(tokens) and tokens[i + 2] in ("half", "quarter"):
                current += FRACTIONS[tokens[i + 2]]
                i += 2
            elif nxt in UNITS or nxt in TENS:
                pass  # "one hundred and twenty"
            else:
                flush()
        else:
            flush()
        i += 1
    flush()
    return out


def numbers_in(text: str) -> list[float]:
    return _digit_numbers(text) + _word_numbers(text)


def contains_number(text: str, value: float, rel_tol: float = 1e-9) -> bool:
    return any(abs(n - value) <= rel_tol * max(1.0, abs(value)) for n in numbers_in(text))
