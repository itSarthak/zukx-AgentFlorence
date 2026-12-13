import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from agentflorence.storage import models
from tests.support.rows import make_attempt, make_branch

pytestmark = pytest.mark.integration


def test_migrations_create_every_table(sessions: sessionmaker[Session]) -> None:
    with sessions() as session:
        tables = set(inspect(session.connection()).get_table_names())
    assert {
        "experiment",
        "branch",
        "attempt",
        "call",
        "call_usage",
        "artifact",
        "attempt_artifact",
        "pause",
        "approval",
        "plan_version",
        "narration",
        "research_addition",
        "gate_result",
        "review_finding",
        "video",
        "job",
        "price",
        "readiness",
        "event",
    } <= tables


def expect_conflict(sessions: sessionmaker[Session], row: Any) -> None:
    with pytest.raises(IntegrityError), sessions.begin() as session:
        session.add(row)


def test_call_key_is_unique(sessions: sessionmaker[Session]) -> None:
    branch = make_branch(sessions)
    attempt = make_attempt(sessions, branch)

    def call() -> models.Call:
        return models.Call(
            attempt_id=attempt,
            branch_id=branch,
            call_key="k",
            kind="llm",
            provider="fake",
            requested_model="m",
            status="intended",
            intent_at=datetime.now(UTC),
            request_hash="h",
        )

    with sessions.begin() as session:
        session.add(call())
    expect_conflict(sessions, call())


def test_one_approval_per_pause(sessions: sessionmaker[Session]) -> None:
    branch = make_branch(sessions)
    with sessions.begin() as session:
        experiment = session.get_one(models.Branch, branch).experiment_id
        pause = models.Pause(branch_id=branch, kind="angle", input_hash="h", status="open")
        session.add(pause)
        session.flush()
        pause_id = pause.id

    def approval() -> models.Approval:
        return models.Approval(
            experiment_id=experiment,
            branch_id=branch,
            pause_id=pause_id,
            decision={},
            decision_hash="d",
            client="web",
        )

    with sessions.begin() as session:
        session.add(approval())
    expect_conflict(sessions, approval())


def test_one_active_job_per_branch(sessions: sessionmaker[Session]) -> None:
    branch = make_branch(sessions)
    with sessions.begin() as session:
        experiment = session.get_one(models.Branch, branch).experiment_id
        session.add(models.Job(experiment_id=experiment, branch_id=branch, status="done"))
        session.add(models.Job(experiment_id=experiment, branch_id=branch, status="queued"))
    expect_conflict(
        sessions, models.Job(experiment_id=experiment, branch_id=branch, status="running")
    )


def test_branch_is_unique_per_experiment_kind_model_and_repetition(
    sessions: sessionmaker[Session],
) -> None:
    branch = make_branch(sessions)
    with sessions() as session:
        first = session.get_one(models.Branch, branch)

    def copy(repetition: int) -> models.Branch:
        return models.Branch(
            experiment_id=first.experiment_id,
            kind=first.kind,
            model_config=first.model_config,
            repetition=repetition,
            run_order=1,
            thread_id=uuid.uuid4().hex,
            status="queued",
            limits={},
        )

    expect_conflict(sessions, copy(1))
    with sessions.begin() as session:
        session.add(copy(2))
