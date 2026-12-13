"""Minimal parent rows for tests that exercise one table."""

import uuid

from sqlalchemy.orm import Session, sessionmaker

from agentflorence.storage import models


def make_branch(sessions: sessionmaker[Session], **kw: object) -> str:
    with sessions.begin() as session:
        experiment = models.Experiment(
            article_hash="a" * 64,
            title="t",
            mode="single",
            run_config={},
            provenance={},
        )
        session.add(experiment)
        session.flush()
        branch = models.Branch(
            experiment_id=experiment.id,
            kind="branch",
            model_config={"model": "fake-writer-good"},
            repetition=1,
            run_order=0,
            thread_id=uuid.uuid4().hex,
            status="running",
            limits={},
            **kw,
        )
        session.add(branch)
        session.flush()
        return branch.id


def make_attempt(sessions: sessionmaker[Session], branch_id: str, step: str = "plan") -> str:
    with sessions.begin() as session:
        attempt = models.Attempt(
            branch_id=branch_id, step=step, ordinal=1, status="running", correlation_id="c"
        )
        session.add(attempt)
        session.flush()
        return attempt.id
