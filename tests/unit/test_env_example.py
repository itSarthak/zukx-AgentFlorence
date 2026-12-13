from pathlib import Path

from agentflorence.core.settings import Settings

ROOT = Path(__file__).resolve().parents[2]


def example() -> dict[str, str]:
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    pairs = (line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))
    return {name.strip(): value.strip() for name, value in pairs}


def test_every_setting_is_documented() -> None:
    missing = {name.upper() for name in Settings.model_fields} - set(example())
    assert not missing


def test_defaults_are_mock_with_empty_keys_and_stated_limits() -> None:
    values = example()
    assert values["PROVIDER_MODE"] == "mock"
    assert all(value == "" for name, value in values.items() if name.endswith("_API_KEY"))
    assert values["DEFAULT_MAX_COST_USD"] == "5"
    assert values["DEFAULT_MAX_TURNS"] == "40"
    assert values["DEFAULT_MAX_MINUTES"] == "30"
    assert values["DEFAULT_REVIEW_ROUNDS"] == "2"
    assert values["DEFAULT_GATE_RETRIES"] == "3"
