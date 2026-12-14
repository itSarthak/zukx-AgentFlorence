"""Which node a branch is in. A pause and its resume are one entry, not two."""

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agentflorence.core.graph import STEPS
from agentflorence.storage import models


def latest(session: Session, branch_id: str, node: str) -> models.NodeRun | None:
    return session.scalar(
        select(models.NodeRun)
        .where(models.NodeRun.branch_id == branch_id, models.NodeRun.node == node)
        .order_by(models.NodeRun.ordinal.desc())
        .limit(1)
    )


def enter(session: Session, branch_id: str, node: str) -> str:
    """Continue an entry that paused, was stopped or crashed; a finished one starts anew."""
    previous = latest(session, branch_id, node)
    if previous is not None and previous.status not in {"succeeded", "reused"}:
        previous.status, previous.error, previous.ended_at = "running", None, None
        return previous.id
    row = models.NodeRun(
        branch_id=branch_id,
        node=node,
        ordinal=previous.ordinal + 1 if previous else 1,
        status="running",
    )
    session.add(row)
    session.flush()
    return row.id


def leave(session: Session, row_id: str, status: str, error: str | None = None) -> None:
    row = session.get_one(models.NodeRun, row_id)
    row.status, row.ended_at = status, models.now()
    row.error = {"message": error} if error else None


def records(session: Session, branch: models.Branch) -> list[dict[str, Any]]:
    """Recorded node entries. A branch older than that record has its earlier steps inferred."""
    rows = session.scalars(
        select(models.NodeRun)
        .where(models.NodeRun.branch_id == branch.id)
        .order_by(models.NodeRun.started_at, models.NodeRun.id)
    ).all()
    pauses = {
        f"{p.kind}_pause": p
        for p in session.scalars(
            select(models.Pause)
            .where(models.Pause.branch_id == branch.id)
            .order_by(models.Pause.created_at)
        )
    }

    def started(row: models.NodeRun) -> datetime:
        # A pause opened before steps were recorded began then, not when it was next resumed.
        # A re-run is never that old, and its copied pauses must not move its rows.
        pause = pauses.get(row.node)
        if pause and not branch.fork and row.ordinal == 1:
            return min(row.started_at, pause.created_at)
        return row.started_at

    found = [
        {
            # The same whether recorded or inferred, so a screen replaces one with the other.
            "id": f"step:{branch.id}:{row.node}:{row.ordinal}",
            "node": row.node,
            "status": row.status,
            "ordinal": row.ordinal,
            "started": started(row),
            "ended": row.ended_at,
            "error": (row.error or {}).get("message"),
        }
        for row in rows
    ]
    attempts = {
        a.step: a
        for a in session.scalars(
            select(models.Attempt)
            .where(models.Attempt.branch_id == branch.id)
            .order_by(models.Attempt.started_at)
        )
    }
    delivered = session.scalar(select(models.Video.id).where(models.Video.branch_id == branch.id))
    evidence = [*(r.node for r in rows), *attempts, *pauses, *(["deliver"] if delivered else [])]
    furthest = max((STEPS.index(n) for n in evidence if n in STEPS), default=-1)

    at = branch.created_at
    recorded = {r.node for r in rows}
    for name in STEPS[: furthest + 1]:
        attempt, pause = attempts.get(name), pauses.get(name)
        if attempt:
            at = attempt.started_at
        elif pause:
            at = pause.created_at
        else:
            # Nothing says when it ran, only that it came after the step before it.
            at += timedelta(microseconds=1)
        if name in recorded:
            continue
        status = "succeeded"
        ended: datetime | None = at
        if attempt:
            status, ended = attempt.status, attempt.ended_at
        elif pause:
            status = "waiting" if pause.status == "open" else "succeeded"
            ended = pause.resolved_at
        found.append(
            {
                "id": f"step:{branch.id}:{name}:1",
                "node": name,
                "status": status,
                "ordinal": 1,
                "started": at,
                "ended": ended,
                "error": None,
            }
        )
    return found
