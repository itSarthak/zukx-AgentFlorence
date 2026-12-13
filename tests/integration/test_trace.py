"""Every step and call, with times, inputs, outputs, errors and media (FR-032)."""

import json
from typing import Any

import pytest
from sqlalchemy import select

from agentflorence.storage import models
from tests.support.harness import Harness

pytestmark = pytest.mark.integration


def calls_of(trace: dict[str, Any]) -> list[dict[str, Any]]:
    return [c for b in trace["branches"] for a in b["attempts"] for c in a["calls"]]


def test_every_step_and_call_is_recorded(app: Harness) -> None:
    run = app.deliver()
    trace = app.client.trace(run)
    attempts = trace["branches"][0]["attempts"]
    steps = [a["step"] for a in attempts]
    for step in ("angles", "plan", "critique", "narration", "scene", "review", "render"):
        assert step in steps
    for attempt in attempts:
        assert attempt["status"] and attempt["started_at"] and attempt["ended_at"]
        assert attempt["latency_ms"] >= 0 and attempt["correlation_id"]
    calls = calls_of(trace)
    assert {c["kind"] for c in calls} >= {"llm", "tool", "tts", "stt", "render"}
    with app.services.sessions() as session:
        assert len(calls) == len(session.scalars(select(models.Call.id)).all())
    for call in calls:
        assert call["status"] == "succeeded", call
        assert call["started_at"] and call["ended_at"] and call["latency_ms"] is not None
        assert call["input"] is not None and call["output"] is not None, call["kind"]
        assert call["usage"], call["kind"]
    llm = next(c for c in calls if c["kind"] == "llm")
    assert llm["input"]["system"] and llm["input"]["messages"]
    assert llm["requested_model"] == llm["served_model"] == "fake-writer-good"
    assert {c["requested_model"] for c in calls if c["kind"] == "tool"} >= {
        "submit_scene",
        "run_checks",
    }


def test_media_are_linked_and_provider_state_is_left_out(app: Harness) -> None:
    run = app.deliver()
    trace = app.client.trace(run)
    text = json.dumps(trace)
    # The fake model returns continuation data, as real adapters do; none of it is shown.
    assert "continuation" not in text
    media = {m["role"]: m["artifact"] for c in calls_of(trace) for m in c["media"]}
    assert {"audio", "video", "still"} <= set(media)
    assert app.client.artifact(media["audio"]).startswith(b"RIFF")
    assert app.client.artifact(media["video"]).startswith(b"mp4:")
    assert len(text) < 2_000_000, "binary content is linked, not inlined"


def test_failed_attempts_gates_findings_and_decisions_are_there(app: Harness) -> None:
    app.services.registry.reviewer = "fake-reviewer-picky"
    run = app.deliver(models=["fake-writer-bad-import"])
    branch = app.client.trace(run)["branches"][0]
    scene = next(a for a in branch["attempts"] if a["step"] == "scene")
    assert [g["passed"] for g in scene["gates"] if g["gate"] == "imports"] == [False, True]
    assert any(a["findings"] for a in branch["attempts"])
    assert [(p["kind"], p["decision"]["client"]) for p in branch["pauses"]] == [
        ("angle", "notebook"),
        ("approval", "notebook"),
    ]
    assert all(p["created_at"] and p["resolved_at"] for p in branch["pauses"])

    failed = app.client.trace(app.deliver(models=["fake-writer-always-fail"]))["branches"][0]
    errors = [a["error"] for a in failed["attempts"] if a["status"] == "failed"]
    assert errors and "layout" in errors[0]["message"]


def test_provider_render_and_queue_time_are_recorded_separately(app: Harness) -> None:
    run = app.deliver()
    times = app.client.trace(run)["branches"][0]["times"]
    for name in ("total_ms", "active_ms", "working_ms", "queue_ms", "provider_ms",
                 "render_ms", "render_wait_ms"):  # fmt: skip
        assert times[name] >= 0, name
    assert times["total_ms"] >= times["active_ms"] >= times["queue_ms"]
