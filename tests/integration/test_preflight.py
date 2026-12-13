"""Each preflight rule of contracts/config-files.md, checked before anything can be spent."""

import shutil
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any, Literal

import pytest
import yaml
from sqlalchemy import func, select

from agentflorence.api import service
from agentflorence.api.deps import ApiDeps
from agentflorence.core.errors import InvalidInputError
from agentflorence.core.settings import Settings
from agentflorence.storage import models
from agentflorence.workflow.worker import publish_readiness
from tests.support.harness import ARTICLE, ROOT

pytestmark = pytest.mark.integration

KEYS = ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "DEEPSEEK_API_KEY", "SARVAM_API_KEY")
Edit = Callable[[dict[str, Any], dict[str, Any]], None]


@pytest.fixture
def build(database_url: str, tmp_path: Path) -> Callable[..., ApiDeps]:
    def make(
        *, mode: Literal["mock", "live"] = "live", edit: Edit | None = None, **settings: Any
    ) -> ApiDeps:
        config = tmp_path / "config"
        shutil.copytree(ROOT / "config", config, dirs_exist_ok=True)
        registry = yaml.safe_load((config / "models.yaml").read_text())
        prices = yaml.safe_load((config / "prices.yaml").read_text())
        # The owner may choose another reviewer. These rules are checked against a known one.
        registry["reviewer"] = "claude-sonnet-5-5"
        if edit:
            edit(registry, prices)
        (config / "models.yaml").write_text(yaml.safe_dump(registry))
        (config / "prices.yaml").write_text(yaml.safe_dump(prices))
        return ApiDeps.build(
            Settings(
                database_url=database_url,
                artifact_dir=str(tmp_path / "artifacts"),
                config_dir=str(config),
                prompts_dir=str(ROOT / "prompts"),
                themes_dir=str(ROOT / "themes"),
                provider_mode=mode,
                **settings,
            )
        )

    return make


def _ready(deps: ApiDeps, *present: str) -> None:
    publish_readiness(deps.sessions, deps.registry.digest, {k: k in present for k in KEYS})


def _check(deps: ApiDeps, model: str, **config: Any) -> dict[str, Any]:
    return service.preflight(deps, {"models": [model], **config})


def _experiments(deps: ApiDeps) -> int:
    with deps.sessions() as session:
        return session.scalar(select(func.count()).select_from(models.Experiment)) or 0


def test_a_complete_live_selection_is_ready(build: Callable[..., ApiDeps]) -> None:
    deps = build()
    _ready(deps, "ANTHROPIC_API_KEY")
    assert _check(deps, "claude-opus-5-5") == {"ready": True, "errors": [], "degradations": []}


@pytest.mark.parametrize("stale", [False, True], ids=["missing", "stale"])
def test_without_fresh_readiness_a_live_run_is_refused_before_queuing(
    build: Callable[..., ApiDeps], stale: bool
) -> None:
    deps = build()
    if stale:
        _ready(deps, "ANTHROPIC_API_KEY")
        with deps.sessions.begin() as session:
            row = session.get_one(models.Readiness, deps.registry.digest)
            row.updated_at = models.now() - timedelta(hours=1)

    with pytest.raises(InvalidInputError, match="ANTHROPIC_API_KEY"):
        service.start(deps, ARTICLE, {"models": ["claude-opus-5-5"]})
    assert _experiments(deps) == 0


def test_a_missing_writer_key_is_refused(build: Callable[..., ApiDeps]) -> None:
    deps = build()
    _ready(deps, "ANTHROPIC_API_KEY")
    result = _check(deps, "gemini-3.8-flash")
    assert not result["ready"]
    assert result["errors"] == ["gemini-3.8-flash: Worker is missing GEMINI_API_KEY"]


def test_a_missing_price_is_refused(build: Callable[..., ApiDeps]) -> None:
    def drop(registry: dict[str, Any], prices: dict[str, Any]) -> None:
        prices["prices"] = [p for p in prices["prices"] if p["ref"] != "anthropic/claude-opus-5-5"]

    deps = build(edit=drop)
    _ready(deps, "ANTHROPIC_API_KEY")
    result = _check(deps, "claude-opus-5-5")
    assert not result["ready"]
    assert any("anthropic/claude-opus-5-5" in problem for problem in result["errors"])


@pytest.mark.parametrize(("rate", "ready"), [(None, False), ("85", True)])
def test_a_rupee_price_needs_an_exchange_rate(
    build: Callable[..., ApiDeps], rate: str | None, ready: bool
) -> None:
    deps = build(inr_per_usd=rate)
    _ready(deps, "ANTHROPIC_API_KEY", "SARVAM_API_KEY")
    result = _check(deps, "claude-opus-5-5", voice={"provider": "sarvam", "voice_id": "default"})
    assert result["ready"] is ready
    assert ready or any("INR exchange rate" in problem for problem in result["errors"])


def test_a_writer_without_images_degrades_and_the_run_records_it(
    build: Callable[..., ApiDeps],
) -> None:
    deps = build()
    _ready(deps, "ANTHROPIC_API_KEY", "DEEPSEEK_API_KEY")
    result = _check(deps, "deepseek-v4-pro")
    assert result["ready"]
    assert any("written diagnostics" in d for d in result["degradations"])
    assert any("repair" in d for d in result["degradations"])

    service.start(deps, ARTICLE, {"models": ["deepseek-v4-pro"]})
    with deps.sessions() as session:
        experiment = session.scalars(select(models.Experiment)).one()
        assert experiment.provenance["degradations"] == result["degradations"]


def test_a_writer_without_native_tools_uses_json_actions(build: Callable[..., ApiDeps]) -> None:
    result = _check(build(mode="mock"), "fake-writer-text-only")
    assert result["ready"]
    assert any("JSON actions" in d for d in result["degradations"])


def test_a_reviewer_without_images_is_refused(build: Callable[..., ApiDeps]) -> None:
    def blind(registry: dict[str, Any], prices: dict[str, Any]) -> None:
        registry["reviewer"] = "deepseek-v4-pro"

    deps = build(edit=blind)
    _ready(deps, "ANTHROPIC_API_KEY", "DEEPSEEK_API_KEY")
    result = _check(deps, "claude-opus-5-5")
    assert not result["ready"]
    assert "The fixed reviewer must accept images" in result["errors"]


def test_an_unsupported_setting_is_refused_with_its_reason(build: Callable[..., ApiDeps]) -> None:
    deps = build()
    _ready(deps, "ANTHROPIC_API_KEY")
    result = _check(deps, "claude-opus-5-5", step_params={"planner": {"temperature": 0.5}})
    assert not result["ready"]
    assert any("effort to control thinking" in problem for problem in result["errors"])
