"""One configuration schema for the web UI and the notebook (FR-023, FR-024)."""

from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Strict(BaseModel):
    # A misspelled setting must fail instead of silently running with the default.
    model_config = ConfigDict(extra="forbid")


class ComparisonMode(StrEnum):
    single = "single"
    scene_writer = "scene_writer"
    end_to_end = "end_to_end"


class StepName(StrEnum):
    angle = "angle"
    research = "research"
    planner = "planner"
    critic = "critic"
    scene_writer = "scene_writer"
    reviewer = "reviewer"


Effort = Literal["low", "medium", "high"]


class StepPrompt(_Strict):
    """An empty field means the versioned default under prompts/."""

    system: str | None = None
    user: str | None = None


class ModelParams(_Strict):
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_output_tokens: int | None = Field(default=None, gt=0)
    effort: Effort | None = None


class VoiceSettings(_Strict):
    provider: Literal["fake", "sarvam", "elevenlabs"] = "fake"
    voice_id: str = "default"
    model: str | None = None
    pace: float | None = Field(default=None, ge=0.5, le=2)
    stability: float | None = Field(default=None, ge=0, le=1)
    other: dict[str, float | str | bool] = Field(default_factory=dict)


class Limits(_Strict):
    max_cost_usd: Decimal = Field(default=Decimal("5"), gt=0)
    max_turns: int = Field(default=40, gt=0)
    max_minutes: int = Field(default=30, gt=0)
    review_rounds: int = Field(default=2, ge=0, le=2)
    gate_retries: int = Field(default=3, ge=0)


class RunConfig(_Strict):
    title: str = ""
    theme: str = "manim-style-ui"
    mode: ComparisonMode = ComparisonMode.single
    models: list[str] = Field(min_length=1)
    shared_model: str | None = None
    repetitions: int = Field(default=1, ge=1, le=10)
    research: bool = False
    prompts: dict[StepName, StepPrompt] = Field(default_factory=dict)
    script_instructions: str = ""
    audio_instructions: str = ""
    step_params: dict[StepName, ModelParams] = Field(default_factory=dict)
    voice: VoiceSettings = Field(default_factory=VoiceSettings)
    limits: Limits = Field(default_factory=Limits)
    shared_limits: Limits = Field(default_factory=Limits)

    @model_validator(mode="after")
    def _mode_matches_selection(self) -> Self:
        if len(set(self.models)) != len(self.models):
            raise ValueError("models must be distinct; use repetitions for repeated runs")
        if self.mode is ComparisonMode.single and (len(self.models) != 1 or self.repetitions != 1):
            raise ValueError("single mode takes one model and one repetition")
        if self.mode is ComparisonMode.scene_writer and not self.shared_model:
            raise ValueError("scene_writer mode needs shared_model for the shared steps")
        return self


def run_config_schema() -> dict[str, Any]:
    return RunConfig.model_json_schema()
