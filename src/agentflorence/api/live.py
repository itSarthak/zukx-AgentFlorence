"""One branch as a list of things that happened, each with a stable id so it can be updated."""

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agentflorence.api import history
from agentflorence.api.deps import ApiDeps
from agentflorence.core.errors import NotFoundError
from agentflorence.core.graph import EDGES, RERUNNABLE, STEPS, kind_of
from agentflorence.observability.aggregate import usage_by_call
from agentflorence.observability.logging import redact
from agentflorence.storage import models, progress

# (when it started, its place among things that started together, id, signature, builder)
_Entry = tuple[datetime, int, str, str, Any]


def graph() -> dict[str, Any]:
    return {
        "nodes": [
            {"id": step, "kind": kind_of(step), "rerunnable": step in RERUNNABLE} for step in STEPS
        ],
        "edges": [{"source": s, "target": t, "conditional": c} for s, t, c in EDGES],
    }


def _iso(at: datetime | None) -> str | None:
    return at.isoformat(timespec="microseconds") if at else None


def _branch(session: Session, branch_id: str) -> models.Branch:
    branch = session.get(models.Branch, branch_id)
    if branch is None:
        raise NotFoundError("no such branch")
    return branch


def _steps(session: Session, branch: models.Branch) -> list[_Entry]:
    def view(record: dict[str, Any]) -> dict[str, Any]:
        return {
            "type": "step",
            **{k: record[k] for k in ("id", "node", "status", "ordinal", "error")},
            "at": _iso(record["started"]),
            "ended_at": _iso(record["ended"]),
        }

    return [
        (
            record["started"],
            0,
            record["id"],
            f"{record['status']} {record['ended']}",
            lambda record=record: view(record),
        )
        for record in progress.records(session, branch)
    ]


def _calls(deps: ApiDeps, session: Session, branch: models.Branch) -> list[_Entry]:
    rows = session.execute(
        select(models.Call, models.Attempt.step)
        .join(models.Attempt, models.Attempt.id == models.Call.attempt_id)
        .where(models.Call.branch_id == branch.id)
    ).all()
    usage = usage_by_call(session, [call.id for call, _ in rows])

    def view(call: models.Call, node: str) -> dict[str, Any]:
        # A tool's arguments are what it did. Model inputs are long and are fetched on demand.
        full = history.call_view(deps, call, usage.get(call.id, []), with_input=call.kind == "tool")
        return {
            "type": "call",
            "id": f"call:{call.id}",
            "call_id": call.id,
            "node": node,
            "kind": call.kind,
            "model": call.requested_model,
            "status": "running" if call.status == "intended" else call.status,
            "at": _iso(call.intent_at),
            "ended_at": _iso(call.ended_at),
            **{k: full[k] for k in ("latency_ms", "cost_usd", "error", "output", "media")},
            **({"input": full["input"]} if call.kind == "tool" else {}),
        }

    return [
        (
            call.intent_at,
            1,
            f"call:{call.id}",
            f"{call.status} {call.ended_at}",
            lambda call=call, node=node: view(call, node),
        )
        for call, node in rows
    ]


def _gates(session: Session, branch: models.Branch) -> list[_Entry]:
    rows = session.execute(
        select(models.GateResult, models.Attempt.step)
        .join(models.Attempt, models.Attempt.id == models.GateResult.attempt_id)
        .where(models.Attempt.branch_id == branch.id)
    ).all()

    def view(row: models.GateResult, node: str) -> dict[str, Any]:
        return {
            "type": "gate",
            "id": f"gate:{row.id}",
            "node": node,
            "gate": row.gate,
            "passed": row.passed,
            "problems": [redact(str(p.get("message", p))) for p in row.detail.get("problems", [])],
            "at": _iso(row.created_at),
        }

    return [
        (row.created_at, 2, f"gate:{row.id}", "", lambda row=row, node=node: view(row, node))
        for row, node in rows
    ]


def _decisions(session: Session, branch: models.Branch) -> list[_Entry]:
    rows = session.execute(
        select(models.Approval, models.Pause.kind)
        .join(models.Pause, models.Pause.id == models.Approval.pause_id)
        .where(models.Approval.branch_id == branch.id)
    ).all()

    def view(row: models.Approval, kind: str) -> dict[str, Any]:
        return {
            "type": "decision",
            "id": f"decision:{row.id}",
            "node": f"{kind}_pause",
            "client": row.client,
            "edits": redact(row.decision),
            "at": _iso(row.decided_at),
        }

    return [
        (row.decided_at, 3, f"decision:{row.id}", "", lambda row=row, kind=kind: view(row, kind))
        for row, kind in rows
    ]


def snapshot(
    deps: ApiDeps, branch_id: str, seen: dict[str, str]
) -> tuple[list[dict[str, Any]], bool]:
    """Items that are new or changed since `seen`, oldest first, and whether the branch is idle:
    no worker has it or is due to, so nothing more happens until someone acts."""
    with deps.sessions() as session:
        branch = _branch(session, branch_id)
        # Read first: everything a job wrote was written before the job was marked done.
        busy = session.scalar(
            select(models.Job.id).where(
                models.Job.branch_id == branch_id, models.Job.status.in_(("queued", "running"))
            )
        )
        entries = [
            *_steps(session, branch),
            *_calls(deps, session, branch),
            *_gates(session, branch),
            *_decisions(session, branch),
        ]
        changed = []
        for _, _, item_id, signature, build in sorted(entries, key=lambda e: e[:3]):
            if seen.get(item_id) != signature:
                seen[item_id] = signature
                changed.append(build())
        return changed, busy is None


def require_branch(deps: ApiDeps, branch_id: str) -> None:
    with deps.sessions() as session:
        _branch(session, branch_id)
