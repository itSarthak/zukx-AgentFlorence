"""Copies finished work from the journal into the trace viewer (FR-037).

The journal is the record. This runs after the fact, only reads, and sends names, times and figures;
prompts and outputs stay here.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from agentflorence.observability.aggregate import summarise, usage_by_call
from agentflorence.observability.logging import get_logger
from agentflorence.storage import models

log = get_logger("mlflow_export")
EXPERIMENT = "agentflorence"


@dataclass(frozen=True)
class SpanRecord:
    name: str
    kind: str
    start_ns: int
    end_ns: int
    ok: bool
    attributes: dict[str, Any]
    children: list["SpanRecord"] = field(default_factory=list)


class Sink(Protocol):
    def emit(self, root: SpanRecord) -> None: ...


class MlflowSink:
    def __init__(self, tracking_uri: str) -> None:
        self.tracking_uri = tracking_uri

    def emit(self, root: SpanRecord) -> None:
        import mlflow

        mlflow.set_tracking_uri(self.tracking_uri)
        experiment = mlflow.set_experiment(EXPERIMENT)

        def send(record: SpanRecord, parent: Any) -> None:
            span = mlflow.start_span_no_context(
                record.name,
                span_type=record.kind.upper(),
                parent_span=parent,
                attributes=record.attributes,
                experiment_id=None if parent else experiment.experiment_id,
                start_time_ns=record.start_ns,
            )
            for child in record.children:
                send(child, span)
            span.end(status="OK" if record.ok else "ERROR", end_time_ns=record.end_ns)

        send(root, None)
        mlflow.flush_trace_async_logging()


def _ns(moment: datetime) -> int:
    return int(moment.timestamp() * 1_000_000_000)


def _figures(calls: list[models.Call], usage: dict[str, list[models.CallUsage]]) -> dict[str, Any]:
    totals = summarise(calls, usage)
    return {
        "cost_usd": totals["cost_usd"]["value"],
        "cost_incomplete": totals["cost_usd"]["incomplete"],
        "input_tokens": totals["input_tokens"]["value"],
        "output_tokens": totals["output_tokens"]["value"],
    }


def _branch_record(session: Session, run_id: str, branch: models.Branch) -> SpanRecord:
    attempts = session.scalars(
        select(models.Attempt)
        .where(models.Attempt.branch_id == branch.id)
        .order_by(models.Attempt.started_at)
    ).all()
    calls = session.scalars(
        select(models.Call)
        .where(models.Call.branch_id == branch.id)
        .order_by(models.Call.intent_at)
    ).all()
    usage = usage_by_call(session, [c.id for c in calls])

    def call_record(call: models.Call) -> SpanRecord:
        return SpanRecord(
            name=f"{call.kind}:{call.requested_model}",
            kind=call.kind,
            start_ns=_ns(call.intent_at),
            end_ns=_ns(call.ended_at or call.intent_at),
            ok=call.status == "succeeded",
            attributes={
                "provider": call.provider,
                "model": call.served_model or call.requested_model,
                "status": call.status,
                **_figures([call], usage),
            },
        )

    steps = [
        SpanRecord(
            name=a.step,
            kind="step",
            start_ns=_ns(a.started_at),
            end_ns=_ns(a.ended_at or a.started_at),
            ok=a.status != "failed",
            attributes={"status": a.status, "attempt": a.ordinal},
            children=[call_record(c) for c in calls if c.attempt_id == a.id],
        )
        for a in attempts
    ]
    model = branch.model_config["model"]
    return SpanRecord(
        name=f"{branch.kind}:{model}",
        kind="branch",
        start_ns=_ns(branch.created_at),
        end_ns=max([s.end_ns for s in steps], default=_ns(branch.created_at)),
        ok=branch.status == "delivered",
        attributes={
            "run_id": run_id,
            "branch_id": branch.id,
            "model": model,
            "status": branch.status,
            **_figures(list(calls), usage),
        },
        children=steps,
    )


def export_run(
    sessions: sessionmaker[Session], sink: Sink, run_id: str, branch_id: str | None = None
) -> bool:
    """Send a run, or one of its branches. A failure is logged and never reaches the run."""
    try:
        with sessions() as session:
            query = select(models.Branch).where(models.Branch.experiment_id == run_id)
            if branch_id:
                query = query.where(models.Branch.id == branch_id)
            records = [_branch_record(session, run_id, b) for b in session.scalars(query)]
        for record in records:
            sink.emit(record)
    except Exception as error:
        log.warning("trace export failed", operation="mlflow.export", error=error)
        return False
    return True
