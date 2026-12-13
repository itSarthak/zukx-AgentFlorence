"""The viewer gets a copy of the journal. Losing it, or failing to send it, changes nothing."""

import pytest
from sqlalchemy import select

from agentflorence.observability.mlflow_export import SpanRecord, export_run
from agentflorence.storage import models
from agentflorence.workflow.runner import make_worker
from tests.support.harness import Harness

pytestmark = pytest.mark.integration


class Recording:
    def __init__(self) -> None:
        self.roots: list[SpanRecord] = []

    def emit(self, root: SpanRecord) -> None:
        self.roots.append(root)


class Exploding:
    calls = 0

    def emit(self, root: SpanRecord) -> None:
        self.calls += 1
        raise ConnectionError("the viewer is down")


def test_spans_come_from_the_journal(app: Harness) -> None:
    run = app.deliver()
    before = app.client.inspect(run)
    sink = Recording()
    assert export_run(app.services.sessions, sink, run)
    [root] = sink.roots
    assert root.attributes["run_id"] == run and root.end_ns >= root.start_ns > 0
    calls = [c for step in root.children for c in step.children]
    with app.services.sessions() as session:
        assert len(calls) == len(session.scalars(select(models.Call.id)).all())
        assert len(root.children) == len(session.scalars(select(models.Attempt.id)).all())
    llm = next(c for c in calls if c.kind == "llm")
    assert llm.attributes["input_tokens"] > 0 and llm.attributes["cost_usd"] is not None
    assert app.client.inspect(run) == before


def test_prompts_and_outputs_are_not_sent(app: Harness) -> None:
    sink = Recording()
    export_run(app.services.sessions, sink, app.deliver())
    assert "Time slicing" not in repr(sink.roots)


def test_an_exporter_failure_does_not_fail_a_run(app: Harness) -> None:
    sink = Exploding()
    app.worker = make_worker(app.services, sink=sink)
    run = app.deliver()
    assert app.branch(run)["status"] == "delivered"
    assert sink.calls == 1
    assert export_run(app.services.sessions, sink, run) is False
