"""Angle, plan and script types shared by the agents, the workflow and the API."""

import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

MIN_WORDS = 65
MAX_WORDS = 100


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Angle(_Strict):
    title: str = Field(min_length=1)
    idea: str = Field(min_length=1)


class Angles(_Strict):
    angles: list[Angle] = Field(min_length=2, max_length=3)


class PlanLine(_Strict):
    """One script line and what the single diagram does while it is spoken."""

    text: str = Field(min_length=1)
    diagram_change: str
    appears: str
    leaves: str
    carries_over: str
    colour_roles: dict[str, str]
    readout: str


class Plan(_Strict):
    lines: list[PlanLine] = Field(min_length=1, max_length=40)

    @property
    def script(self) -> str:
        return " ".join(line.text.strip() for line in self.lines)

    @property
    def word_count(self) -> int:
        return len(self.script.split())

    def warnings(self) -> list[str]:
        # A warning only: the measured duration of the narration is what decides.
        if MIN_WORDS <= self.word_count <= MAX_WORDS:
            return []
        return [
            f"the script has {self.word_count} words; {MIN_WORDS}-{MAX_WORDS} usually "
            "gives 20-30 seconds"
        ]


class Finding(_Strict):
    line: int
    problem: str
    fix: str


class Critique(_Strict):
    findings: list[Finding]


def canonical_json(value: Any) -> bytes:
    """Stable bytes, so the same content always has the same hash."""
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
