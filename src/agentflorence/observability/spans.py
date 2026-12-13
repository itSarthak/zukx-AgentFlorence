"""One attempt row per try of a step, with status, times and working time (FR-032)."""

import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from agentflorence.observability.logging import get_logger, redact
from agentflorence.storage import models

log = get_logger("spans")


@dataclass(frozen=True)
class Span:
    attempt_id: str
    branch_id: str
    step: str
    correlation_id: str


class Spans:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    @contextmanager
    def attempt(
        self, branch_id: str, step: str, *, waiting: tuple[type[BaseException], ...] = ()
    ) -> Iterator[Span]:
        """Record a step. Exceptions listed in `waiting` are pauses, not failures."""
        correlation_id = uuid.uuid4().hex
        with self._sessions.begin() as session:
            earlier = session.scalar(
                select(func.count())
                .select_from(models.Attempt)
                .where(models.Attempt.branch_id == branch_id, models.Attempt.step == step)
            )
            row = models.Attempt(
                branch_id=branch_id,
                step=step,
                ordinal=(earlier or 0) + 1,
                status="running",
                correlation_id=correlation_id,
            )
            session.add(row)
            session.flush()
            span = Span(row.id, branch_id, step, correlation_id)
        started = time.monotonic()
        try:
            yield span
        except waiting:
            self._close(span, started, "waiting", None)
            raise
        except Exception as error:
            self._close(
                span,
                started,
                "failed",
                {"type": type(error).__name__, "message": redact(str(error))},
            )
            log.error("step failed", operation=step, correlation_id=correlation_id, error=error)
            raise
        self._close(span, started, "succeeded", None)

    def _close(self, span: Span, started: float, status: str, error: dict[str, str] | None) -> None:
        elapsed = int((time.monotonic() - started) * 1000)
        with self._sessions.begin() as session:
            row = session.get_one(models.Attempt, span.attempt_id)
            row.status, row.error, row.ended_at = status, error, datetime.now(UTC)
            branch = session.get_one(models.Branch, span.branch_id, with_for_update=True)
            branch.working_ms += elapsed
