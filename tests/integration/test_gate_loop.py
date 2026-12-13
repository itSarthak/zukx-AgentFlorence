import json

import pytest
from sqlalchemy import select

from agentflorence.storage import models
from tests.support.harness import Harness

pytestmark = pytest.mark.integration


def writer_requests(app: Harness) -> list[list[str]]:
    return [[p.type for m in r.messages for p in m.content] for r in app.llm.requests if r.tools]


def gate_rows(app: Harness, gate: str) -> list[models.GateResult]:
    with app.services.sessions() as session:
        return list(
            session.scalars(
                select(models.GateResult)
                .where(models.GateResult.gate == gate)
                .order_by(models.GateResult.created_at)
            )
        )


def test_overflow_returns_the_reason_and_failing_frame_to_the_writer(app: Harness) -> None:
    run = app.deliver(models=["fake-writer-overflow"])
    branch = app.branch(run)
    assert branch["status"] == "delivered", branch["stop_reason"]
    assert [r.passed for r in gate_rows(app, "layout")][:2] == [False, True]
    retry = next(r for r in app.llm.requests if r.tools and len(r.messages) > 3)
    text = json.dumps([m.model_dump() for m in retry.messages])
    assert "outside" in text and '"image"' in text
    assert "layout" in [g["gate"] for g in branch["gates"]]


def test_retry_limit_then_one_fresh_attempt_then_failed_without_a_video(app: Harness) -> None:
    run = app.deliver(models=["fake-writer-always-fail"])
    branch = app.branch(run)
    assert branch["status"] == "failed"
    assert "layout" in branch["stop_reason"] and branch["video"] is None
    checks = [j for j in app.renderer.jobs if j["kind"] == "check"]
    assert len(checks) == 5  # first try, three retries, one fresh attempt
    assert not [j for j in app.renderer.jobs if j["kind"] == "video"]
    fresh = [r for r in app.llm.requests if r.tools and len(r.messages) == 1]
    assert len(fresh) == 2


def test_a_forbidden_import_is_returned_then_fixed(app: Harness) -> None:
    run = app.deliver(models=["fake-writer-bad-import"])
    assert app.branch(run)["status"] == "delivered"
    assert gate_rows(app, "imports")[0].passed is False


def test_the_reviewer_gets_two_fix_rounds_and_leftovers_are_shown(app: Harness) -> None:
    app.services.registry.reviewer = "fake-reviewer-picky"
    run = app.deliver()
    branch = app.branch(run)
    assert branch["status"] == "delivered"
    reviews = [r for r in app.llm.requests if (r.output_schema or {}).get("title") == "Review"]
    assert len(reviews) == 3 and all(len(r.messages) == 1 for r in reviews)
    assert all(r.model == "fake-reviewer-picky" for r in reviews)
    assert len([j for j in app.renderer.jobs if j["kind"] == "check"]) == 3  # every fix re-gated
    unresolved = [f for f in branch["findings"] if not f["resolved"]]
    assert len(unresolved) == 1 and "crowded" in unresolved[0]["text"]


def test_a_video_that_fails_its_gate_is_not_delivered(app: Harness) -> None:
    app.renderer.fail_video = True
    run = app.deliver()
    branch = app.branch(run)
    assert branch["status"] == "failed" and branch["video"] is None
    assert "video" in branch["stop_reason"]


def test_a_bad_narration_reopens_approval_with_the_reason(app: Harness) -> None:
    run = app.start()
    app.drain()
    app.pick(run)
    app.approve(run, voice={"provider": "fake", "other": {"fake_duration_s": 33}})
    pause = app.open_pause(run)
    assert pause["kind"] == "approval" and "33" in pause["reason"]
    assert app.branch(run)["narration"] is None
    assert not [j for j in app.renderer.jobs]
    with app.services.sessions() as session:
        assert session.scalars(select(models.Narration.status)).all() == ["rejected"]
    app.approve(run, voice={"provider": "fake"})
    assert app.branch(run)["status"] == "delivered"
