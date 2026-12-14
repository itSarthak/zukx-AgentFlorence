"""The worker records every node it enters, so a screen can show where a branch is."""

from itertools import pairwise

import pytest
from sqlalchemy import select

from agentflorence.core.graph import EDGES, STEPS
from agentflorence.storage import models
from agentflorence.workflow.graph import build_graph
from tests.support.harness import Harness

pytestmark = pytest.mark.integration


def rows(app: Harness) -> list[models.NodeRun]:
    with app.services.sessions() as session:
        return list(session.scalars(select(models.NodeRun).order_by(models.NodeRun.started_at)))


def test_the_compiled_graph_has_the_declared_shape() -> None:
    compiled = build_graph({name: lambda state: {} for name in STEPS}, None)  # type: ignore[arg-type]
    drawn = {(e.source, e.target, e.conditional) for e in compiled.get_graph().edges}
    assert drawn == set(EDGES)
    assert all((a, b) in {(s, t) for s, t, _ in EDGES} for a, b in pairwise(STEPS))


def test_a_pause_is_recorded_as_waiting_and_reused_on_resume(app: Harness) -> None:
    run = app.start()
    app.drain()
    assert [(r.node, r.status) for r in rows(app)] == [
        ("ingest", "succeeded"),
        ("angles", "succeeded"),
        ("angle_pause", "waiting"),
    ]
    app.pick(run)
    pauses = [r for r in rows(app) if r.node == "angle_pause"]
    assert [(r.status, r.ordinal) for r in pauses] == [("succeeded", 1)]


def test_every_step_of_a_delivered_branch_succeeded(app: Harness) -> None:
    app.deliver()
    found = rows(app)
    assert [r.node for r in found] == list(STEPS)
    assert {r.status for r in found} == {"succeeded"}
    assert all(r.ended_at and r.ended_at >= r.started_at for r in found)


def test_a_failed_step_records_why(app: Harness) -> None:
    app.renderer.fail_video = True
    app.deliver()
    render = next(r for r in rows(app) if r.node == "render")
    assert render.status == "failed"
    assert render.error and "loudness" in render.error["message"]
    assert "deliver" not in [r.node for r in rows(app)]
