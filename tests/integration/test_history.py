"""One history row per run, with totals that equal the call journal (FR-031, FR-033, FR-034)."""

from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select

from agentflorence.storage import models
from tests.support.harness import Harness

pytestmark = pytest.mark.integration


def journal(app: Harness, run_id: str) -> list[tuple[models.Call, models.CallUsage]]:
    with app.services.sessions() as session:
        query = (
            select(models.Call, models.CallUsage)
            .join(models.CallUsage, models.CallUsage.call_id == models.Call.id)
            .join(models.Branch, models.Branch.id == models.Call.branch_id)
            .where(models.Branch.experiment_id == run_id)
        )
        return [(call, usage) for call, usage in session.execute(query)]


def row_for(app: Harness, run_id: str) -> dict[str, Any]:
    return next(r for r in app.client.runs() if r["id"] == run_id)


def test_one_row_per_run_with_totals_equal_to_the_journal(app: Harness) -> None:
    run = app.deliver()
    app.client.rate(app.branch(run)["id"], 4, "")
    other = app.start()
    app.drain()
    assert [r["id"] for r in app.client.runs()] == [other, run]

    row = row_for(app, run)
    assert row["title"] == "Free CPU" and row["status"] == "delivered"
    assert row["models"] == ["fake-writer-good"] and row["voice"] == "fake"
    assert row["created_at"]
    assert row["videos"] == [
        {"branch_id": app.branch(run)["id"], "model": "fake-writer-good", "rating": 4}
    ]
    entries = journal(app, run)
    cost = sum((u.cost_usd for _, u in entries if u.cost_usd is not None), Decimal(0))
    llm = [u for c, u in entries if c.kind == "llm"]
    totals = row["totals"]
    assert Decimal(totals["cost_usd"]["value"]) == cost > 0
    assert totals["input_tokens"]["value"] == sum(u.input_tokens or 0 for u in llm)
    assert totals["output_tokens"]["value"] == sum(u.output_tokens or 0 for u in llm)
    assert totals["total_tokens"]["value"] == sum(
        (u.input_tokens or 0) + (u.output_tokens or 0) for u in llm
    )
    assert not totals["cost_usd"]["incomplete"]
    assert row["total_time_ms"] >= row["active_time_ms"] > 0


def test_time_waiting_for_the_user_is_not_active_time(app: Harness) -> None:
    run = app.deliver()
    hour = timedelta(hours=1)
    with app.services.sessions.begin() as session:
        experiment = session.get_one(models.Experiment, run)
        experiment.created_at -= hour
        first = session.scalars(select(models.Pause).order_by(models.Pause.created_at)).first()
        assert first is not None
        first.created_at -= hour - timedelta(seconds=1)
    row = row_for(app, run)
    assert row["total_time_ms"] > 3_600_000
    assert 0 < row["active_time_ms"] < 120_000


def test_unknown_usage_marks_the_totals_incomplete(app: Harness) -> None:
    run = app.deliver()
    before = row_for(app, run)["totals"]
    with app.services.sessions.begin() as session:
        usage = session.scalars(
            select(models.CallUsage)
            .join(models.Call, models.Call.id == models.CallUsage.call_id)
            .where(models.Call.kind == "llm")
        ).first()
        assert usage is not None
        lost_cost, lost_output = usage.cost_usd, usage.output_tokens
        usage.cost_usd = usage.output_tokens = None
    after = row_for(app, run)["totals"]
    assert lost_cost is not None and lost_output is not None
    for name in ("cost_usd", "output_tokens", "total_tokens"):
        assert after[name]["incomplete"], name
    assert Decimal(after["cost_usd"]["value"]) == Decimal(before["cost_usd"]["value"]) - lost_cost
    assert after["output_tokens"]["value"] == before["output_tokens"]["value"] - lost_output


def test_branch_and_step_totals_add_up_to_the_run(app: Harness) -> None:
    run = app.deliver()
    branch = app.branch(run)
    row = row_for(app, run)
    assert branch["totals"]["cost_usd"] == row["totals"]["cost_usd"]
    steps = sum(Decimal(s["cost_usd"]["value"] or 0) for s in branch["steps"])
    assert steps == Decimal(row["totals"]["cost_usd"]["value"])
