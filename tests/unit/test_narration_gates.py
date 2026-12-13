import pytest

from agentflorence.audio.verify import check_duration, check_transcript
from agentflorence.core.numbers import numbers_in


@pytest.mark.parametrize(
    ("seconds", "passes"), [(20.0, True), (30.0, True), (35.0, True), (19.9, False), (35.1, False)]
)
def test_duration_gate(seconds: float, passes: bool) -> None:
    outcome = check_duration(seconds)
    assert outcome.passed is passes and outcome.gate == "narration"


SCRIPT = "A free server gives one tenth of a core to fifty users and costs nothing at all today."


def test_identical_and_number_forms_pass() -> None:
    assert check_transcript(SCRIPT, SCRIPT).passed
    heard = SCRIPT.replace("fifty", "50").replace("today.", "today")
    assert check_transcript(SCRIPT, heard).passed


def test_ten_percent_of_words_may_differ() -> None:
    words = SCRIPT.split()  # 19 words, so one may differ and two may not
    assert check_transcript(SCRIPT, " ".join(["The", *words[1:]])).passed
    outcome = check_transcript(SCRIPT, " ".join(["The", "paid", *words[2:]]))
    assert not outcome.passed and "differ" in outcome.reason


def test_every_number_must_match_even_within_tolerance() -> None:
    outcome = check_transcript(SCRIPT, SCRIPT.replace("fifty", "fifteen"))
    assert not outcome.passed and "50" in outcome.reason


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("fifty", ["50"]),
        ("twenty-five", ["25"]),
        ("one hundred and twenty", ["120"]),
        ("two thousand three hundred", ["2300"]),
        ("three point eight", ["3.8"]),
        ("1,000 users and 99.5%", ["1000", "99.5"]),
        ("one idea at a time", []),  # "one" alone is a determiner, not a claim
        ("one tenth of 10 cores", ["10"]),
        ("US$5 and 40ms", ["5", "40"]),
    ],
)
def test_numbers_are_normalised(text: str, expected: list[str]) -> None:
    assert numbers_in(text) == expected
