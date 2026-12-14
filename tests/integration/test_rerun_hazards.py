"""The awkward cases of re-running and watching: crashes, loops, other clients and old records."""

import json
import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import delete, select, text

from agentflorence.api.client import ApiError
from agentflorence.audio.verify import check_duration
from agentflorence.storage import models
from agentflorence.workflow import fork
from agentflorence.workflow.nodes import narration
from agentflorence.workflow.worker import publish_readiness
from tests.integration.test_narration_pipeline import ListeningVoice, TimedVoice
from tests.integration.test_rerun import branch_of, open_pause, rerun, steps
from tests.support.harness import Harness

pytestmark = pytest.mark.integration

TOO_LONG = {"provider": "fake", "other": {"fake_duration_s": 36}}


def waiting_after_a_rejected_take(app: Harness) -> str:
    run = app.start()
    app.drain()
    app.pick(run)
    app.approve(run, voice=TOO_LONG)
    assert app.open_pause(run)["reason"]
    return run


def test_a_fork_resumed_after_its_source_moved_on_uses_what_it_copied(
    app: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = waiting_after_a_rejected_take(app)
    real = fork.write_checkpoint

    def crash(*args: Any) -> None:
        monkeypatch.setattr(fork, "write_checkpoint", real)
        raise RuntimeError("died between the copy and the checkpoint")

    monkeypatch.setattr(fork, "write_checkpoint", crash)
    new = rerun(app, run, "narration")
    plan = app.open_pause(run)["payload"]["plan"]
    plan["lines"][0]["text"] += " Again."
    app.approve(run, plan=plan, voice={"provider": "fake"})
    app.client.resume(new)
    app.drain()
    assert open_pause(app, run, new, "approval")["reason"]


def test_a_fork_of_a_fork_does_not_see_what_happened_after_the_first_fork(
    app: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = app.start()
    app.drain()
    app.pick(run)

    def unavailable(*args: Any) -> None:
        raise RuntimeError("the voice service is down")

    with monkeypatch.context() as patch:
        patch.setattr(narration, "synthesize", unavailable)
        app.approve(run)
    source = app.branch(run)
    assert source["status"] == "failed"
    first = rerun(app, run, "narration")
    assert branch_of(app, run, first)["status"] == "delivered"

    with monkeypatch.context() as patch:
        patch.setattr(narration, "check_duration", lambda seconds: check_duration(99))
        app.client.resume(source["id"])
        app.drain()
    assert open_pause(app, run, source["id"], "approval")["reason"]

    second = app.client.rerun(first, "approval_pause")["branch_id"]
    app.drain()
    assert open_pause(app, run, second, "approval")["reason"] is None


def test_rerunning_a_reopened_approval_keeps_the_reason_and_the_voice(app: Harness) -> None:
    run = waiting_after_a_rejected_take(app)
    original = app.open_pause(run)
    new = rerun(app, run, "approval_pause")
    pause = open_pause(app, run, new, "approval")
    assert pause["reason"] == original["reason"]
    assert pause["payload"]["voice"] == original["payload"]["voice"]


def test_a_rerun_takes_locks_in_the_same_order_as_a_decision(app: Harness) -> None:
    run = app.start()
    app.drain()
    branch = app.branch(run)["id"]
    created: list[dict[str, str]] = []
    other = threading.Thread(target=lambda: created.append(app.client.rerun(branch, "angles")))
    with app.services.sessions.begin() as session:
        session.get_one(models.Branch, branch, with_for_update=True)
        other.start()
        time.sleep(0.5)
        # A decision holds the branch and then changes the run. A re-run that already held the
        # run while waiting for the branch would deadlock with it.
        session.execute(text("SET LOCAL lock_timeout = '3s'"))
        session.execute(
            text("SELECT 1 FROM experiment WHERE id = :id FOR NO KEY UPDATE"), {"id": run}
        )
    other.join(timeout=10)
    assert created


def test_a_rerun_is_checked_against_the_voice_it_will_really_use(app: Harness) -> None:
    services = app.services
    services.settings.provider_mode = "live"
    keys = {"ANTHROPIC_API_KEY": True, "DEEPSEEK_API_KEY": True, "ELEVENLABS_API_KEY": True}
    publish_readiness(services.sessions, services.registry.digest, keys)
    for provider in ("anthropic", "deepseek"):
        services.providers.override(provider, app.llm)
    services.tts["elevenlabs"] = TimedVoice()
    services.transcribers["elevenlabs"] = stt = ListeningVoice()
    run = app.start()
    app.drain()
    app.pick(run)
    lines = app.open_pause(run)["payload"]["plan"]["lines"]
    stt.script = " ".join(line["text"] for line in lines)
    app.approve(run, voice={"provider": "elevenlabs", "voice_id": "test-voice"})
    assert app.branch(run)["status"] == "delivered"

    publish_readiness(
        services.sessions, services.registry.digest, {**keys, "ELEVENLABS_API_KEY": False}
    )
    with pytest.raises(ApiError) as refused:
        app.client.rerun(app.branch(run)["id"], "narration")
    assert refused.value.status == 422 and "ELEVENLABS" in refused.value.message
    # The narration is already frozen, so rendering again needs no voice at all.
    app.client.rerun(app.branch(run)["id"], "render")


class WorkerKilled(BaseException):
    pass


def test_cancelling_after_the_worker_died_leaves_no_step_running(
    app: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = app.start()

    async def die(*args: Any, **kwargs: Any) -> None:
        raise WorkerKilled

    with monkeypatch.context() as patch:
        patch.setattr(app.llm, "generate", die)
        with pytest.raises(WorkerKilled):
            app.worker.run_once()
    branch = app.branch(run)["id"]
    app.client.cancel(branch)
    with app.services.sessions.begin() as session:
        job = session.scalars(select(models.Job)).one()
        job.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    app.drain()
    assert steps(app, branch)["angles"] == "cancelled"


def test_the_decision_feed_masks_values_under_secret_names(app: Harness) -> None:
    run = app.start()
    app.drain()
    app.pick(run)
    app.approve(run, voice={"provider": "fake", "other": {"api_key": "hunter2hunter2"}})
    assert "hunter2" not in json.dumps(app.client.live(app.branch(run)["id"]))


def test_an_inferred_step_keeps_its_id_once_it_is_recorded(app: Harness) -> None:
    run = app.start()
    app.drain()
    with app.services.sessions.begin() as session:
        session.execute(delete(models.NodeRun))
    branch = app.branch(run)["id"]

    def pause_ids() -> list[str]:
        return [i["id"] for i in app.client.live(branch) if i.get("node") == "angle_pause"]

    inferred = pause_ids()
    app.pick(run)
    assert [i for i in pause_ids() if i.startswith("step:")] == inferred


def test_the_stream_ends_while_the_branch_waits_for_the_owner(app: Harness) -> None:
    run = app.start()
    app.drain()
    body = app.http.get(f"/api/branches/{app.branch(run)['id']}/live").text
    assert "event: end" in body


def test_a_reopened_approval_keeps_a_voice_chosen_two_decisions_back(app: Harness) -> None:
    run = waiting_after_a_rejected_take(app)
    app.approve(run)  # no voice sent, so the earlier choice still applies
    original = app.open_pause(run)
    new = rerun(app, run, "approval_pause")
    voice = open_pause(app, run, new, "approval")["payload"]["voice"]
    assert voice == original["payload"]["voice"]
    assert voice["other"] == {"fake_duration_s": 36}


def test_rendering_again_needs_no_model_key(app: Harness) -> None:
    run = app.deliver()
    app.services.settings.provider_mode = "live"  # no worker key is published
    branch = app.branch(run)["id"]
    with pytest.raises(ApiError):
        app.client.rerun(branch, "scene")
    app.client.rerun(branch, "render")


def test_a_call_input_masks_values_under_secret_names(app: Harness) -> None:
    run = app.start()
    app.drain()
    app.pick(run)
    app.approve(run, voice={"provider": "fake", "other": {"api_key": "hunter2hunter2"}})
    branch = app.branch(run)["id"]
    spoken = next(i for i in app.client.live(branch) if i.get("kind") == "tts")
    shown = json.dumps(app.client.call(spoken["call_id"]))
    assert "hunter2" not in shown and "[redacted]" in shown


def test_a_pause_from_before_step_records_still_comes_before_its_decision(app: Harness) -> None:
    run = app.start()
    app.drain()
    with app.services.sessions.begin() as session:
        session.execute(delete(models.NodeRun))
    app.pick(run)
    items = app.client.live(app.branch(run)["id"])
    order = [i["type"] for i in items if i.get("node") == "angle_pause"]
    assert order == ["step", "decision"]
