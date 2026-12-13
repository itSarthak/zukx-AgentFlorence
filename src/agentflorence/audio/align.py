"""Map provider time anchors to the original words used in captions and cues."""

from collections.abc import Sequence
from difflib import SequenceMatcher
from itertools import pairwise
from math import isfinite

from agentflorence.audio.base import Word
from agentflorence.audio.verify import _words
from agentflorence.core.numbers import numbers_in

type _Span = tuple[float, float]


def _parts(words: Sequence[str]) -> list[tuple[str, int]]:
    return [
        (part, index)
        for index, word in enumerate(words)
        for part in word.replace("%", " percent").split()
    ]


def _groups(parts: list[tuple[str, int]]) -> list[tuple[str, range]]:
    """Keep offsets into the source while collapsing forms like 'sixty four' to '64'."""
    canonical = [_words(text) for text, _ in parts]
    keys = [tokens[0] if tokens else "" for tokens in canonical]
    spelled = [
        text[0].isalpha() and (key.replace(".", "").isdigit() or key == "one")
        for (text, _), key in zip(parts, keys, strict=True)
    ]
    groups = []
    i = 0
    while i < len(parts):
        end = i + 1
        key = keys[i]
        if spelled[i]:
            while end < len(parts):
                if spelled[end]:
                    end += 1
                elif keys[end] in {"and", "point"} and end + 1 < len(parts) and spelled[end + 1]:
                    end += 2
                else:
                    break
            if end > i + 1:
                number = numbers_in(" ".join(text for text, _ in parts[i:end]))
                if len(number) == 1:
                    key = number[0]
                else:
                    end = i + 1
        if key:
            groups.append((key, range(i, end)))
        i = end
    return groups


def _divide(start: float, end: float, count: int) -> list[_Span]:
    cuts = [start + (end - start) * i / count for i in range(count)] + [end]
    return list(pairwise(cuts))


def _give_zero_width_words_time(timings: list[_Span], duration: float) -> None:
    if duration == 0 or all(start < end for start, end in timings):
        return
    # Tight anchors may leave no gap for a missing word. Borrow at most a millisecond
    # per word and reserve that space for any words still to come.
    minimum = min(0.001, duration / (2 * len(timings)))
    previous = 0.0
    for index, (start, end) in enumerate(timings):
        remaining = len(timings) - index - 1
        start = min(max(start, previous), duration - (remaining + 1) * minimum)
        end = min(max(end, start + minimum), duration - remaining * minimum)
        timings[index] = start, end
        previous = end


def align_words(script: str, timed_words: Sequence[Word], audio_seconds: float) -> list[Word]:
    """Preserve ordered text anchors and fill gaps with estimates in the available audio."""
    if not isfinite(audio_seconds) or audio_seconds < 0:
        raise ValueError("expected a finite, non-negative audio duration")
    words = script.split()
    heard = [
        word
        for word in timed_words
        if isfinite(word.start) and isfinite(word.end) and word.start <= word.end
    ]
    script_parts = _parts(words)
    heard_parts = _parts([word.text for word in heard])
    expected = _groups(script_parts)
    actual = _groups(heard_parts)
    part_times = [
        span
        for word in heard
        for span in _divide(word.start, word.end, len(word.text.replace("%", " percent").split()))
    ]

    anchors: dict[int, _Span] = {}
    matcher = SequenceMatcher(
        None, [key for key, _ in expected], [key for key, _ in actual], autojunk=False
    )
    for left, right, size in matcher.get_matching_blocks():
        for offset in range(size):
            script_range = expected[left + offset][1]
            heard_range = actual[right + offset][1]
            spans = part_times[heard_range.start : heard_range.stop]
            if len(spans) != len(script_range):
                spans = _divide(spans[0][0], spans[-1][1], len(script_range))
            for index, (start, end) in zip(script_range, spans, strict=True):
                owner = script_parts[index][1]
                anchors[owner] = (anchors.get(owner, (start, end))[0], end)

    timings: list[_Span] = []
    for index, (start, end) in [*anchors.items(), (len(words), (audio_seconds, audio_seconds))]:
        previous = timings[-1][1] if timings else 0.0
        start = max(previous, min(start, audio_seconds))
        end = max(start, min(end, audio_seconds))
        timings.extend(_divide(previous, start, index - len(timings)))
        if index < len(words):
            timings.append((start, end))
    _give_zero_width_words_time(timings, audio_seconds)
    return [
        Word(text=text, start=start, end=end)
        for text, (start, end) in zip(words, timings, strict=True)
    ]
