"""Numbers in one canonical form, so "fifty" equals "50". Mirrors renderer/gates/numbers.mjs."""

import re

_UNITS = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
_TENS_WORDS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_TENS = {w: (i + 2) * 10 for i, w in enumerate(_TENS_WORDS)}
_SCALES = {"hundred": 100, "thousand": 1000, "million": 1_000_000, "billion": 1_000_000_000}
_TOKEN = re.compile(r"\d[\d,]*(?:\.\d+)?|[a-z]+")


def _word_value(word: str) -> int | None:
    return _UNITS.index(word) if word in _UNITS else _TENS.get(word)


def _format(value: float) -> str:
    return f"{value:.6f}".rstrip("0").rstrip(".")


def numbers_in(text: str) -> list[str]:
    tokens: list[str] = _TOKEN.findall(text.lower())
    found: list[str] = []
    i = 0

    def at(index: int) -> str:
        return tokens[index] if index < len(tokens) else ""

    while i < len(tokens):
        if tokens[i][0].isdigit():
            found.append(_format(float(tokens[i].replace(",", ""))))
            i += 1
            continue
        if _word_value(tokens[i]) is None and tokens[i] not in _SCALES:
            i += 1
            continue
        total, current, words, first = 0, 0, 0, tokens[i]
        while i < len(tokens):
            word = tokens[i]
            value = _word_value(word)
            if value is not None:
                current += value
            elif word == "hundred":
                current = (current or 1) * 100
            elif word in _SCALES:
                total += (current or 1) * _SCALES[word]
                current = 0
            elif word == "and" and words and _word_value(at(i + 1)) is not None:
                i += 1
                continue
            else:
                break
            words += 1
            i += 1
        result: float = total + current
        if at(i) == "point" and _word_value(at(i + 1)) is not None:
            digits = ""
            i += 1
            while (value := _word_value(at(i))) is not None and value < 10:
                digits += str(value)
                i += 1
            result += float(f"0.{digits}")
            words += 1
        # "one idea" counts nothing; "one" on its own is read as a determiner.
        if not (words == 1 and first == "one"):
            found.append(_format(result))
    return found
