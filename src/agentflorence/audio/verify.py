"""Narration gates, run as soon as audio exists, so a bad take stops before scene writing."""

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from agentflorence.core.numbers import numbers_in

MIN_SECONDS = 20.0
# The script aims for 20-30 s. A take that runs a little over is still accepted.
MAX_SECONDS = 35.0
MAX_DIFFERENT = 0.10


@dataclass(frozen=True)
class GateOutcome:
    gate: str
    passed: bool
    reason: str = ""
    detail: dict[str, Any] = field(default_factory=dict)


def check_duration(seconds: float) -> GateOutcome:
    passed = MIN_SECONDS <= seconds <= MAX_SECONDS
    reason = (
        ""
        if passed
        else f"the narration lasts {seconds:.1f} s; it must last "
        f"{MIN_SECONDS:.0f}-{MAX_SECONDS:.0f} s"
    )
    return GateOutcome("narration", passed, reason, {"seconds": round(seconds, 3)})


def _words(text: str) -> list[str]:
    """Words with numbers in one form, so spelling a number differently is not a difference."""
    words = []
    for raw in re.split(r"\s+", text.lower().replace("%", " percent")):
        cleaned = re.sub(r"[^a-z0-9.\-']", "", raw).strip(".-'")
        if not cleaned:
            continue
        found = numbers_in(cleaned)
        words.append(found[0] if len(found) == 1 else cleaned.replace("-", "").replace("'", ""))
    return words


def _distance(a: list[str], b: list[str]) -> int:
    row = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, right in enumerate(b, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (left != right))
    return row[-1]


def check_transcript(script: str, heard: str) -> GateOutcome:
    expected, actual = _words(script), _words(heard)
    share = _distance(expected, actual) / max(len(expected), 1)
    wanted, got = Counter(numbers_in(script)), Counter(numbers_in(heard))
    reasons = []
    if wanted != got:
        missing, extra = sorted((wanted - got).elements()), sorted((got - wanted).elements())
        reasons.append(f"numbers do not match (missing {missing}, unexpected {extra})")
    if share > MAX_DIFFERENT:
        reasons.append(f"{share:.0%} of the words differ; at most {MAX_DIFFERENT:.0%} may")
    detail = {"different": round(share, 3), "transcript": heard}
    return GateOutcome("transcript", not reasons, "; ".join(reasons), detail)
