from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from agentflorence.core.errors import ProviderError
from agentflorence.providers.base import GenerationRequest, GenerationResult
from agentflorence.storage import models
from agentflorence.workflow.renderer_client import HttpRenderer
from tests.support.harness import Harness, build_harness

pytestmark = pytest.mark.integration


class WorkerKilled(BaseException):
    pass


def crash(*args: Any, **kwargs: Any) -> None:
    raise WorkerKilled


@pytest.mark.parametrize(
    "stage", ["before_intent", "after_intent", "after_send", "after_outcome", "before_checkpoint"]
)
def test_restart_around_the_journal(
    app: Harness, database_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stage: str
) -> None:
    run = app.start()
    paid = app.services.paid
    generate = app.llm.generate
    finish = paid.ledger.finish

    async def send_then_crash(*args: Any, **kwargs: Any) -> Any:
        await generate(*args, **kwargs)
        raise WorkerKilled

    def finish_then_crash(*args: Any, **kwargs: Any) -> None:
        finish(*args, **kwargs)
        raise WorkerKilled

    with monkeypatch.context() as patch:
        if stage == "before_intent":
            patch.setattr(paid.ledger, "begin", crash)
        elif stage == "after_intent":
            patch.setattr(app.llm, "generate", crash)
        elif stage == "after_send":
            patch.setattr(app.llm, "generate", send_then_crash)
        elif stage == "after_outcome":
            patch.setattr(paid.ledger, "finish", crash)
        else:
            patch.setattr(paid.ledger, "finish", finish_then_crash)
        with pytest.raises(WorkerKilled):
            app.worker.run_once()

    with app.services.sessions.begin() as session:
        job = session.scalars(select(models.Job)).one()
        job.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    first_sends = len(app.llm.requests)
    app.services.close()
    restarted = build_harness(database_url, tmp_path)
    try:
        restarted.drain()
        branch = restarted.branch(run)
        if stage in {"after_intent", "after_send", "after_outcome"}:
            assert branch["status"] == "blocked_unknown_call"
            assert not restarted.llm.requests
            restarted.web.authorize_retry(branch["blocked_call_id"])
            restarted.drain()
            with restarted.services.sessions() as session:
                rows = session.scalars(select(models.Call).order_by(models.Call.intent_at)).all()
            assert [row.status for row in rows] == ["unknown", "succeeded"]
            assert rows[0].call_key != rows[1].call_key
            assert restarted.llm.requests[0].call_key == rows[1].call_key
        assert restarted.open_pause(run)["kind"] == "angle"
        expected = 2 if stage in {"after_send", "after_outcome"} else 1
        assert first_sends + len(restarted.llm.requests) == expected
    finally:
        restarted.services.close()


def test_renderer_unavailable_retries_and_manual_resume_replays_paid_work(
    app: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = app.start()
    app.drain()
    app.pick(run)
    renderer = HttpRenderer("http://renderer", pause_s=0)
    attempts = 0

    def unreachable(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ConnectError("offline", request=request)

    monkeypatch.setattr(
        renderer,
        "_http",
        httpx.Client(base_url="http://renderer", transport=httpx.MockTransport(unreachable)),
    )
    app.services.renderer = renderer
    app.approve(run)
    branch = app.branch(run)
    assert branch["status"] == "failed"
    assert "renderer is unavailable" in branch["stop_reason"]
    assert attempts == 3
    sends = len(app.llm.requests)
    app.services.renderer = app.renderer
    app.client.resume(branch["id"])
    app.drain()
    assert app.branch(run)["status"] == "delivered"
    with app.services.sessions() as session:
        calls = session.scalars(select(models.Call).where(models.Call.kind == "llm")).all()
    assert len(calls) == len(app.llm.requests)
    assert len(calls) >= sends


def test_resume_sends_a_failed_call_again_under_a_new_key(app: Harness) -> None:
    original = app.llm.generate
    keys: list[str] = []

    async def overloaded_once(request: GenerationRequest) -> GenerationResult:
        keys.append(request.call_key)
        if len(keys) == 1:
            raise ProviderError("overloaded", billing="not_billed")
        return await original(request)

    app.llm.generate = overloaded_once  # type: ignore[method-assign]
    run = app.start()
    app.drain()
    branch = app.branch(run)
    assert branch["status"] == "failed" and branch["stop_reason"] == "overloaded"

    app.web.resume(branch["id"])
    app.drain()
    assert app.branch(run)["status"] == "waiting"
    assert keys[0] != keys[1]
    with app.services.sessions() as session:
        calls = session.scalars(select(models.Call).order_by(models.Call.intent_at)).all()
    assert [c.status for c in calls] == ["failed", "succeeded"]


def test_a_rate_limit_that_outlasts_its_retries_fails_and_can_still_be_resumed(
    app: Harness,
) -> None:
    original = app.llm.generate
    keys: list[str] = []
    waits: list[float] = []

    async def limited_for_six(request: GenerationRequest) -> GenerationResult:
        keys.append(request.call_key)
        if len(keys) <= 6:
            raise ProviderError("rate limit", billing="not_billed", retryable=True)
        return await original(request)

    app.llm.generate = limited_for_six  # type: ignore[method-assign]
    app.services.paid.pause = waits.append
    run = app.start()
    app.drain()
    assert app.branch(run)["status"] == "failed"
    assert len(keys) == 6 and waits == [5.0, 10.0, 20.0, 40.0, 60.0]

    app.web.resume(app.branch(run)["id"])
    app.drain()
    assert app.branch(run)["status"] == "waiting"
    assert len(set(keys)) == len(keys)
