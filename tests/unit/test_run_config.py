import json
from decimal import Decimal

import pytest
from pydantic import ValidationError

from agentflorence.core.run_config import (
    ComparisonMode,
    Limits,
    ModelParams,
    RunConfig,
    StepName,
    StepPrompt,
    VoiceSettings,
    run_config_schema,
)


def full_config() -> RunConfig:
    return RunConfig(
        prompts={StepName.planner: StepPrompt(system="s", user="u")},
        script_instructions="short sentences",
        audio_instructions="spell numbers out",
        models=["fake-writer-good", "fake-writer-overflow"],
        step_params={
            StepName.planner: ModelParams(temperature=0.3, max_output_tokens=900, effort="low")
        },
        research=True,
        voice=VoiceSettings(
            provider="fake",
            voice_id="v1",
            model="m1",
            pace=1.1,
            stability=0.5,
            other={"style": 0.2},
        ),
        mode=ComparisonMode.scene_writer,
        shared_model="fake-writer-good",
        limits=Limits(max_cost_usd=Decimal("1.5"), max_turns=10, max_minutes=5),
        shared_limits=Limits(max_cost_usd=Decimal("2")),
        repetitions=3,
        theme="manim-style-ui",
    )


def test_round_trip_keeps_every_field() -> None:
    config = full_config()
    assert RunConfig.model_validate_json(config.model_dump_json()) == config


def test_schema_exports_every_setting_of_fr_023() -> None:
    schema = run_config_schema()
    json.dumps(schema)
    names = (
        "prompts script_instructions audio_instructions models step_params research voice mode "
        "shared_model limits shared_limits repetitions theme"
    )
    for name in names.split():
        assert name in schema["properties"], name
    params = schema["$defs"]["ModelParams"]["properties"]
    assert set(params) == {"temperature", "max_output_tokens", "effort"}
    voice = schema["$defs"]["VoiceSettings"]["properties"]
    assert {"provider", "voice_id", "pace", "stability", "other"} <= set(voice)


def test_limit_defaults() -> None:
    limits = Limits()
    assert (limits.max_cost_usd, limits.max_turns, limits.max_minutes) == (Decimal("5"), 40, 30)
    assert (limits.review_rounds, limits.gate_retries) == (2, 3)


@pytest.mark.parametrize(
    "bad",
    [
        {"models": []},
        {"models": ["a", "a"]},
        {"mode": "single", "models": ["a", "b"]},
        {"mode": "single", "repetitions": 2},
        {"mode": "scene_writer", "models": ["a", "b"], "shared_model": None},
        {"repetitions": 0},
        {"unknown_setting": 1},
    ],
)
def test_invalid_configs_are_refused(bad: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        RunConfig.model_validate({"models": ["fake-writer-good"], **bad})
