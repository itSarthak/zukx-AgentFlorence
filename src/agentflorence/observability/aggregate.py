"""Totals come from the call journal. Unknown is reported as unknown (FR-033, FR-034)."""

from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agentflorence.core.usage import (
    MoneyTotal,
    Total,
    UsageLine,
    input_total,
    sum_known,
    sum_money,
    total_tokens,
)
from agentflorence.storage import models


def money_view(total: MoneyTotal) -> dict[str, Any]:
    value = None if total.value is None else format(total.value.normalize(), "f")
    return {"value": value, "incomplete": total.incomplete}


def _line(row: models.CallUsage) -> UsageLine:
    return UsageLine(**{name: getattr(row, name) for name in UsageLine.model_fields})


def summarise(calls: list[models.Call], usage: dict[str, list[models.CallUsage]]) -> dict[str, Any]:
    """Cost covers every call; token counts cover model calls only."""
    costs: list[Decimal | None] = []
    tokens: dict[str, list[int | None]] = defaultdict(list)
    for call in calls:
        rows = usage.get(call.id, [])
        # A request known to be unbilled costs nothing; one without usage lines is unknown.
        unbilled = (
            bool(call.error)
            and call.error is not None
            and (call.error.get("billing") == "not_billed")
        )
        if not rows:
            costs.append(Decimal(0) if unbilled else None)
            if call.kind == "llm" and not unbilled:
                for name in ("input", "cache_read", "cache_write", "output", "reasoning"):
                    tokens[name].append(None)
                tokens["total"].append(None)
            continue
        for row in rows:
            costs.append(row.cost_usd)
            if call.kind == "llm":
                line = _line(row)
                tokens["input"].append(input_total(line))
                tokens["cache_read"].append(line.cache_read_tokens)
                tokens["cache_write"].append(line.cache_write_tokens)
                tokens["output"].append(line.output_tokens)
                tokens["reasoning"].append(line.reasoning_tokens)
                tokens["total"].append(total_tokens(line))

    def count(name: str) -> dict[str, Any]:
        total: Total = sum_known(tokens[name])
        return total.model_dump()

    return {
        "calls": len(calls),
        "cost_usd": money_view(sum_money(costs)),
        "input_tokens": count("input"),
        "cache_read_tokens": count("cache_read"),
        "cache_write_tokens": count("cache_write"),
        "output_tokens": count("output"),
        "reasoning_tokens": count("reasoning"),
        "total_tokens": count("total"),
    }


def _milliseconds(attempt: models.Attempt) -> int:
    if attempt.ended_at is None:
        return 0
    return int((attempt.ended_at - attempt.started_at).total_seconds() * 1000)


TERMINAL = frozenset({"delivered", "failed", "stopped_limit", "cancelled"})


def _covered(intervals: list[tuple[datetime, datetime]]) -> float:
    """Seconds covered by at least one interval."""
    total, reached = 0.0, None
    for start, end in sorted(intervals):
        if reached is None or start > reached:
            total += max((end - start).total_seconds(), 0)
            reached = end
        elif end > reached:
            total += (end - reached).total_seconds()
            reached = end
    return total


def elapsed_times(
    session: Session, started: datetime, branches: list[models.Branch]
) -> tuple[int, int]:
    """Total time, and active time: total less the time spent waiting only for the user."""
    ids = [b.id for b in branches]
    attempts = session.scalars(
        select(models.Attempt).where(models.Attempt.branch_id.in_(ids))
    ).all()
    pauses = session.scalars(select(models.Pause).where(models.Pause.branch_id.in_(ids))).all()
    now = datetime.now(UTC)
    if all(b.status in TERMINAL for b in branches):
        ends = [a.ended_at for a in attempts] + [p.resolved_at for p in pauses]
        finished = max((e for e in ends if e), default=started)
    else:
        finished = now

    def clip(start: datetime, end: datetime | None) -> tuple[datetime, datetime]:
        return max(start, started), min(end or now, finished)

    working = [clip(a.started_at, a.ended_at) for a in attempts]
    paused = [clip(p.created_at, p.resolved_at) for p in pauses]
    waiting = _covered(working + paused) - _covered(working)
    total = max((finished - started).total_seconds(), 0)
    return int(total * 1000), int(max(total - waiting, 0) * 1000)


def usage_by_call(session: Session, call_ids: list[str]) -> dict[str, list[models.CallUsage]]:
    grouped: dict[str, list[models.CallUsage]] = defaultdict(list)
    rows = session.scalars(
        select(models.CallUsage)
        .where(models.CallUsage.call_id.in_(call_ids))
        .order_by(models.CallUsage.ordinal)
    )
    for row in rows:
        grouped[row.call_id].append(row)
    return grouped


def branch_metrics(session: Session, branch_id: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Per-step and total figures for one branch, in the order steps first ran."""
    attempts = session.scalars(
        select(models.Attempt)
        .where(models.Attempt.branch_id == branch_id)
        .order_by(models.Attempt.started_at)
    ).all()
    calls = list(
        session.scalars(
            select(models.Call)
            .where(models.Call.branch_id == branch_id)
            .order_by(models.Call.intent_at)
        )
    )
    usage = usage_by_call(session, [c.id for c in calls])
    by_step: dict[str, list[models.Attempt]] = defaultdict(list)
    for attempt in attempts:
        by_step[attempt.step].append(attempt)
    steps = []
    for step, tries in by_step.items():
        ids = {a.id for a in tries}
        steps.append(
            {
                "step": step,
                "status": tries[-1].status,
                "attempts": len(tries),
                "latency_ms": sum(_milliseconds(a) for a in tries),
                **summarise([c for c in calls if c.attempt_id in ids], usage),
            }
        )
    totals = {"latency_ms": sum(s["latency_ms"] for s in steps), **summarise(calls, usage)}
    return steps, totals
