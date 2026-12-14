"""One leased job at a time, so branches do not compete for providers or the renderer."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from agentflorence.storage import models
from agentflorence.storage.status import set_status

LEASE = timedelta(seconds=30)


@dataclass(frozen=True)
class Claim:
    job_id: str
    experiment_id: str
    branch_id: str
    fence_token: int


class LeaseLostError(Exception):
    """A newer worker may already own the branch."""


class CancelledError(Exception):
    """The user stopped this execution of the branch."""


_current_claim: ContextVar[Claim | None] = ContextVar("current_claim", default=None)


@contextmanager
def claimed(claim: Claim) -> Iterator[None]:
    token = _current_claim.set(claim)
    try:
        yield
    finally:
        _current_claim.reset(token)


def _owned_job(session: Session, claim: Claim) -> models.Job | None:
    job = session.get(models.Job, claim.job_id, with_for_update=True)
    if (
        job is None
        or job.status != "running"
        or job.fence_token != claim.fence_token
        or job.lease_expires_at is None
        or job.lease_expires_at <= datetime.now(UTC)
    ):
        return None
    return job


def lock_branch(
    session: Session, branch_id: str, *, allow_cancelled: bool = False
) -> models.Branch:
    """Hold ownership through commit, in the same lock order as claim and API changes."""
    branch = session.get_one(models.Branch, branch_id, with_for_update=True)
    claim = _current_claim.get()
    if claim is not None:
        job = _owned_job(session, claim)
        if claim.branch_id != branch_id or job is None:
            raise LeaseLostError
        if job.cancel_requested and not allow_cancelled:
            raise CancelledError
    return branch


def guard_checkpoint(session: Session) -> None:
    claim = _current_claim.get()
    if claim is not None:
        # Completed work can checkpoint after cancellation. An expired worker cannot write.
        lock_branch(session, claim.branch_id, allow_cancelled=True)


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
            # Serialize competing claimers across branches without holding a lock during work.
            if not session.scalar(text("SELECT pg_try_advisory_xact_lock(61392, 1)")):
                return None
            now = datetime.now(UTC)
            if session.scalar(
                select(models.Job.id)
                .where(models.Job.status == "running", models.Job.lease_expires_at > now)
                .limit(1)
            ):
                return None
            candidate = session.execute(
                select(models.Branch, models.Job.id)
                .join(models.Job, models.Job.branch_id == models.Branch.id)
                .where(
                    or_(
                        models.Job.status == "queued",
                        (models.Job.status == "running")
                        & or_(
                            models.Job.lease_expires_at <= now,
                            models.Job.lease_expires_at.is_(None),
                        ),
                    )
                )
                .order_by(models.Branch.run_order, models.Job.queued_at)
                .limit(1)
                .with_for_update(skip_locked=True, of=models.Branch)
            ).first()
            if candidate is None:
                return None
            branch, job_id = candidate
            job = session.get_one(models.Job, job_id, with_for_update=True)
            if job.status == "running" and job.lease_expires_at and job.lease_expires_at > now:
                return None  # A heartbeat extended the lease while the candidate was selected.
            if job.status == "running":
                self._close_abandoned_attempts(session, branch, job)
            if branch.status == "cancelled":
                job.status = "done"
                return None
            job.status = "running"
            job.lease_owner = owner
            job.heartbeat_at = now
            job.lease_expires_at = now + LEASE
            job.fence_token += 1
            job.attempts += 1
            job.cancel_requested = False
            set_status(session, branch, "running")
            return Claim(job.id, job.experiment_id, job.branch_id, job.fence_token)

    @staticmethod
    def _close_abandoned_attempts(session: Session, branch: models.Branch, job: models.Job) -> None:
        for row in session.scalars(
            select(models.Attempt).where(
                models.Attempt.branch_id == branch.id, models.Attempt.status == "running"
            )
        ):
            # The last heartbeat is the last evidence of work. Lease downtime is queue time.
            ended = max(row.started_at, job.heartbeat_at or row.started_at)
            branch.working_ms += int((ended - row.started_at).total_seconds() * 1000)
            row.ended_at = ended
            row.status = "failed"
            row.error = {"type": "LeaseLostError", "message": "the worker lease expired"}
        # A node records its end before its checkpoint, so one still running did not finish.
        for node in session.scalars(
            select(models.NodeRun).where(
                models.NodeRun.branch_id == branch.id, models.NodeRun.status == "running"
            )
        ):
            node.ended_at = max(node.started_at, job.heartbeat_at or node.started_at)
            node.status = "cancelled" if branch.status == "cancelled" else "failed"
            node.error = {"message": "the worker lease expired"}

    def heartbeat(self, claim: Claim) -> bool:
        with self._sessions.begin() as session:
            # Claimers must see a renewal before they decide no live job exists.
            session.execute(text("SELECT pg_advisory_xact_lock(61392, 1)"))
            job = _owned_job(session, claim)
            if job is None:
                return False
            now = datetime.now(UTC)
            job.heartbeat_at = now
            job.lease_expires_at = now + LEASE
            return True

    def finish(self, claim: Claim, status: str | None = None, reason: str | None = None) -> bool:
        with self._sessions.begin() as session:
            branch = session.get_one(models.Branch, claim.branch_id, with_for_update=True)
            job = _owned_job(session, claim)
            if job is None:
                return False
            # A pause decision or resume can arrive while this worker still owns the job.
            if branch.status == "queued" and (job.cancel_requested or status == "waiting"):
                job.status = "queued"
                job.queued_at = datetime.now(UTC)
            else:
                job.status = "done"
                if status is not None and not job.cancel_requested:
                    set_status(session, branch, status, reason)
            return True
