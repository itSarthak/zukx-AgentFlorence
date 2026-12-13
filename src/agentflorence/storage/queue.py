"""One job at a time, so branches do not compete for providers or the renderer."""

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from agentflorence.storage import models


@dataclass(frozen=True)
class Claim:
    job_id: str
    experiment_id: str
    branch_id: str


def enqueue(session: Session, experiment_id: str, branch_id: str) -> None:
    """Part of the caller's transaction, so a decision and its job commit together."""
    session.execute(
        insert(models.Job)
        .values(experiment_id=experiment_id, branch_id=branch_id, status="queued")
        .on_conflict_do_nothing(
            index_elements=["branch_id"], index_where=text("status IN ('queued', 'running')")
        )
    )


class Queue:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def claim(self, owner: str) -> Claim | None:
        with self._sessions.begin() as session:
            job = session.scalar(
                select(models.Job)
                .join(models.Branch, models.Branch.id == models.Job.branch_id)
                .where(models.Job.status == "queued")
                .order_by(models.Branch.run_order, models.Job.queued_at)
                .limit(1)
                .with_for_update(skip_locked=True, of=models.Job)
            )
            if job is None:
                return None
            job.status = "running"
            job.lease_owner = owner
            job.heartbeat_at = datetime.now(UTC)
            job.attempts += 1
            return Claim(job.id, job.experiment_id, job.branch_id)

    def finish(self, job_id: str, status: str = "done") -> None:
        with self._sessions.begin() as session:
            job = session.get_one(models.Job, job_id)
            branch = session.get_one(models.Branch, job.branch_id, with_for_update=True)
            # A decision that arrived while the job was still running could not add a second job,
            # so this one goes back on the queue instead of being closed.
            job.status = "queued" if branch.status == "queued" else status
