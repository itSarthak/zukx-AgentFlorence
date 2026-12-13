from itertools import pairwise

import pytest

from agentflorence.audio.base import Word


def test_aligns_number_spans_in_both_directions_and_ignores_extra_words() -> None:
    from agentflorence.audio.align import align_words

    script = "At sixty four percent, we saved 105 units."
    result = align_words(
        script,
        [
            Word(text=text, start=start, end=end)
            for text, start, end in [
                ("At", 0.1, 0.2),
                ("64%", 0.3, 0.7),
                ("um", 0.8, 0.9),
                ("we", 1, 1.2),
                ("saved", 1.3, 1.5),
                ("one", 1.6, 1.7),
                ("hundred", 1.8, 2),
                ("and", 2.1, 2.2),
                ("five", 2.3, 2.5),
                ("units", 2.6, 2.9),
            ]
        ],
        3,
    )
    assert [word.text for word in result] == script.split()
    assert result[1].start == 0.3
    assert result[3].end == 0.7
    assert result[4].start == 1
    assert (result[6].start, result[6].end) == (1.6, 2.5)
    assert all(left.end <= right.start for left, right in pairwise(result))


def test_interpolates_missed_words_and_bounds_bad_provider_times() -> None:
    from agentflorence.audio.align import align_words

    result = align_words(
        "A missed word here.",
        [
            Word(text="A", start=-1, end=0.25),
            Word(text="word", start=0.75, end=1.25),
            Word(text="here", start=1, end=5),
        ],
        2,
    )
    assert [(w.start, w.end) for w in result] == [(0, 0.25), (0.25, 0.75), (0.75, 1.25), (1.25, 2)]


def test_no_timed_anchors_yields_even_intervals() -> None:
    from agentflorence.audio.align import align_words

    result = align_words("a b", [Word(text="a", start=float("nan"), end=1)], 2)
    assert [(w.start, w.end) for w in result] == [(0, 1), (1, 2)]
    assert align_words("", [], 0) == []
    with pytest.raises(ValueError):
        align_words("a", [], float("inf"))


def test_estimates_have_positive_width_when_anchors_leave_no_gap() -> None:
    from agentflorence.audio.align import align_words

    result = align_words(
        "Left missing right.",
        [Word(text="Left", start=0, end=1), Word(text="right", start=1, end=2)],
        2,
    )
    assert result[0].start == 0
    assert result[-1].end == 2
    assert all(word.start < word.end for word in result)
    assert all(left.end <= right.start for left, right in pairwise(result))
