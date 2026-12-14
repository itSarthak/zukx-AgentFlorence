"""History, trace and exports, all read from the journal (FR-031 to FR-037)."""

import base64
import binascii
import csv
import hashlib
import io
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agentflorence.api import service
from agentflorence.api.deps import ApiDeps
from agentflorence.core.errors import NotFoundError
from agentflorence.core.usage import sum_money
from agentflorence.observability.aggregate import (
    elapsed_times,
    money_view,
    summarise,
    usage_by_call,
)
from agentflorence.observability.logging import REDACTED, redact, secret_name
from agentflorence.storage import models

_FORMULA = ("=", "+", "-", "@", "\t", "\r")
_PROVIDER_STATE = "continuation"
CSV_COLUMNS = (
    "date",
    "run_id",
    "article",
    "models",
    "voice",
    "status",
    "cost_usd",
    "cost_incomplete",
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "tokens_incomplete",
    "total_time_s",
    "active_time_s",
    "ratings",
)


def _experiment(session: Session, run_id: str) -> models.Experiment:
    experiment = session.get(models.Experiment, run_id)
    if experiment is None:
        raise NotFoundError("no such run")
    return experiment


def _calls(session: Session, branch_ids: list[str]) -> list[models.Call]:
    return list(
        session.scalars(
            select(models.Call)
            .where(models.Call.branch_id.in_(branch_ids))
            .order_by(models.Call.intent_at, models.Call.id)
        )
    )


def _row(session: Session, experiment: models.Experiment) -> dict[str, Any]:
    branches = service.branches_of(session, experiment.id)
    calls = _calls(session, [b.id for b in branches])
    total_ms, active_ms = elapsed_times(session, experiment.created_at, branches)
    working = sum(b.working_ms for b in branches)
    return {
        "id": experiment.id,
        "created_at": experiment.created_at.isoformat(),
        "title": experiment.title,
        "mode": experiment.mode,
        "models": experiment.run_config["models"],
        "voice": experiment.run_config["voice"]["provider"],
        "status": service.run_status(b.status for b in branches),
        "totals": {
            "latency_ms": working,
            **summarise(calls, usage_by_call(session, [c.id for c in calls])),
        },
        "total_time_ms": total_ms,
        "active_time_ms": active_ms,
        "videos": [
            {"branch_id": b.id, "model": b.model_config["model"], "rating": b.rating}
            for b in branches
            if b.status == "delivered" and b.kind == "branch"
        ],
    }


def runs(deps: ApiDeps) -> list[dict[str, Any]]:
    with deps.sessions() as session:
        query = select(models.Experiment).order_by(models.Experiment.created_at.desc())
        return [_row(session, experiment) for experiment in session.scalars(query)]


class _Reader:
    """Turns stored requests and responses into what a person may read."""

    def __init__(self, deps: ApiDeps) -> None:
        self.deps = deps
        self.media: list[dict[str, str]] = []

    def link(self, digest: str, role: str) -> str | None:
        try:
            self.deps.artifacts.media_type(digest)
        except NotFoundError:
            return None
        if {"role": role, "artifact": digest} not in self.media:
            self.media.append({"role": role, "artifact": digest})
        return digest

    def linked(self, encoded: str, role: str) -> dict[str, Any]:
        """Replace inlined binary content with a link to the stored file."""
        try:
            digest = hashlib.sha256(base64.b64decode(encoded, validate=True)).hexdigest()
        except binascii.Error:
            return {"artifact": None}
        return {"artifact": self.link(digest, role)}

    def clean(self, value: Any) -> Any:
        """Drop opaque provider state and binary content, and mask anything shaped like a key."""
        if isinstance(value, dict):
            if value.get("type") == "image" and isinstance(value.get("data"), str):
                return {"type": "image", **self.linked(value["data"], "still")}
            return {
                # An export cleans a trace again, where the audio is already a link.
                key: REDACTED
                if item and secret_name(key)
                else self.linked(item, "audio")
                if key == "wav" and isinstance(item, str)
                else self.clean(item)
                for key, item in value.items()
                if key != _PROVIDER_STATE
            }
        if isinstance(value, list):
            return [
                self.clean(item)
                for item in value
                if not (isinstance(item, dict) and item.get("type") == _PROVIDER_STATE)
            ]
        return redact(value) if isinstance(value, str) else value

    def content(self, digest: str | None) -> Any:
        if digest is None:
            return None
        try:
            data = self.deps.artifacts.get(digest)
        except NotFoundError:
            return None
        try:
            return self.clean(json.loads(data))
        except ValueError:
            return {"text": redact(data.decode("utf-8", errors="replace"))}


def _usage_view(row: models.CallUsage) -> dict[str, Any]:
    names = (
        "model",
        "input_tokens",
        "cache_read_tokens",
        "cache_write_tokens",
        "output_tokens",
        "reasoning_tokens",
        "characters",
        "searches",
        "currency",
        "price_version",
    )
    money = ("audio_seconds", "cost_native", "cost_usd", "fx_rate")
    amounts = {n: None if (v := getattr(row, n)) is None else format(v, "f") for n in money}
    return {**{n: getattr(row, n) for n in names}, **amounts}


def call_view(
    deps: ApiDeps, call: models.Call, usage: list[models.CallUsage], *, with_input: bool = True
) -> dict[str, Any]:
    reader = _Reader(deps)
    if not with_input:
        given: Any = None
    elif call.kind == "stt":
        digest = deps.artifacts.get(call.request_hash).decode()
        given = {"audio": reader.link(digest, "audio")}
    else:
        given = reader.content(call.request_hash)
    output = reader.content(call.response_hash)
    if call.kind == "render" and isinstance(output, dict):
        produced = output.get("artifacts", {})
        if "video" in produced:
            reader.link(produced["video"], "video")
        for still in produced.get("stills", []):
            reader.link(still, "still")
    unbilled = bool(call.error) and (call.error or {}).get("billing") == "not_billed"
    costs = [u.cost_usd for u in usage] if usage else [] if unbilled else [None]
    return {
        "id": call.id,
        "kind": call.kind,
        "provider": call.provider,
        "requested_model": call.requested_model,
        "served_model": call.served_model,
        "provider_request_id": call.provider_request_id,
        "status": call.status,
        "started_at": call.intent_at.isoformat(),
        "ended_at": call.ended_at.isoformat() if call.ended_at else None,
        "latency_ms": call.latency_ms,
        "error": reader.clean(call.error),
        "usage": [_usage_view(u) for u in usage],
        "cost_usd": money_view(sum_money(costs)),
        "input": given,
        "output": output,
        "media": reader.media,
    }


def _branch_trace(
    deps: ApiDeps, session: Session, experiment: models.Experiment, branch: models.Branch
) -> dict[str, Any]:
    calls = _calls(session, [branch.id])
    usage = usage_by_call(session, [c.id for c in calls])
    views = {c.id: call_view(deps, c, usage.get(c.id, [])) for c in calls}
    attempts = session.scalars(
        select(models.Attempt)
        .where(models.Attempt.branch_id == branch.id)
        .order_by(models.Attempt.started_at, models.Attempt.id)
    ).all()
    ids = [a.id for a in attempts]
    gates = session.scalars(
        select(models.GateResult)
        .where(models.GateResult.attempt_id.in_(ids))
        .order_by(models.GateResult.created_at, models.GateResult.gate)
    ).all()
    findings = session.scalars(
        select(models.ReviewFinding)
        .where(models.ReviewFinding.attempt_id.in_(ids))
        .order_by(models.ReviewFinding.round, models.ReviewFinding.id)
    ).all()
    pauses = session.execute(
        select(models.Pause, models.Approval)
        .outerjoin(models.Approval, models.Approval.pause_id == models.Pause.id)
        .where(models.Pause.branch_id == branch.id)
        .order_by(models.Pause.created_at)
    )

    total_ms, active_ms = elapsed_times(session, experiment.created_at, [branch])
    provider = sum(c.latency_ms or 0 for c in calls if c.kind in ("llm", "tts", "stt", "search"))
    renders = [v for v in views.values() if v["kind"] == "render"]
    rendering = sum(((v["output"] or {}).get("timings") or {}).get("total_ms", 0) for v in renders)
    waited = sum(v["latency_ms"] or 0 for v in renders)

    return {
        "id": branch.id,
        "kind": branch.kind,
        "model": branch.model_config["model"],
        "repetition": branch.repetition,
        "status": branch.status,
        "stop_reason": branch.stop_reason,
        "times": {
            "total_ms": total_ms,
            "active_ms": active_ms,
            "working_ms": branch.working_ms,
            "queue_ms": max(active_ms - branch.working_ms, 0),
            "provider_ms": provider,
            "render_ms": rendering,
            "render_wait_ms": max(waited - rendering, 0),
        },
        "totals": summarise(calls, usage),
        "pauses": [
            {
                "kind": pause.kind,
                "status": pause.status,
                "reason": pause.reason,
                "created_at": pause.created_at.isoformat(),
                "resolved_at": pause.resolved_at.isoformat() if pause.resolved_at else None,
                "decision": {
                    "client": approval.client,
                    "edits": redact(approval.decision),
                    "decided_at": approval.decided_at.isoformat(),
                }
                if approval
                else None,
            }
            for pause, approval in pauses
        ],
        "attempts": [
            {
                "id": a.id,
                "step": a.step,
                "ordinal": a.ordinal,
                "status": a.status,
                "correlation_id": a.correlation_id,
                "started_at": a.started_at.isoformat(),
                "ended_at": a.ended_at.isoformat() if a.ended_at else None,
                "latency_ms": int((a.ended_at - a.started_at).total_seconds() * 1000)
                if a.ended_at
                else None,
                "error": a.error,
                "calls": [views[c.id] for c in calls if c.attempt_id == a.id],
                "gates": [
                    {
                        "gate": g.gate,
                        "passed": g.passed,
                        "policy_version": g.policy_version,
                        "detail": _Reader(deps).clean(g.detail),
                        "artifact": g.artifact_hash,
                    }
                    for g in gates
                    if g.attempt_id == a.id
                ],
                "findings": [
                    {
                        "round": f.round,
                        "severity": f.severity,
                        "text": redact(f.text),
                        "frame": f.frame,
                        "resolved": f.resolved,
                    }
                    for f in findings
                    if f.attempt_id == a.id
                ],
            }
            for a in attempts
        ],
    }


def call(deps: ApiDeps, call_id: str) -> dict[str, Any]:
    with deps.sessions() as session:
        row = session.get(models.Call, call_id)
        if row is None:
            raise NotFoundError("no such call")
        return call_view(deps, row, usage_by_call(session, [row.id]).get(row.id, []))


def trace(deps: ApiDeps, run_id: str) -> dict[str, Any]:
    with deps.sessions() as session:
        experiment = _experiment(session, run_id)
        return {
            "run": {
                "id": experiment.id,
                "title": redact(experiment.title),
                "created_at": experiment.created_at.isoformat(),
                "provenance": experiment.provenance,
            },
            "branches": [
                _branch_trace(deps, session, experiment, branch)
                for branch in service.branches_of(session, experiment.id)
            ],
        }


def export_run(deps: ApiDeps, run_id: str) -> dict[str, Any]:
    """The whole record of one run. Every string is checked for key shapes on the way out."""
    run = service.inspect(deps, run_id)
    article = deps.artifacts.get(run["article_hash"]).decode("utf-8", errors="replace")
    record = {"run": run, "trace": trace(deps, run_id), "article": article}
    result: dict[str, Any] = _Reader(deps).clean(record)
    return result


def _cell(value: Any) -> str:
    """A spreadsheet must not run a cell as a formula."""
    text = "unknown" if value is None else redact(str(value))
    return f"'{text}" if str(text).startswith(_FORMULA) else str(text)


def history_csv(deps: ApiDeps) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(CSV_COLUMNS)
    for row in runs(deps):
        totals = row["totals"]
        ratings = "; ".join(
            f"{v['model']}: {v['rating']}" for v in row["videos"] if v["rating"] is not None
        )
        writer.writerow(
            _cell(value)
            for value in (
                row["created_at"],
                row["id"],
                row["title"],
                "; ".join(row["models"]),
                row["voice"],
                row["status"],
                totals["cost_usd"]["value"],
                "yes" if totals["cost_usd"]["incomplete"] else "no",
                totals["input_tokens"]["value"],
                totals["output_tokens"]["value"],
                totals["total_tokens"]["value"],
                "yes" if totals["total_tokens"]["incomplete"] else "no",
                round(row["total_time_ms"] / 1000, 1),
                round(row["active_time_ms"] / 1000, 1),
                ratings,
            )
        )
    return out.getvalue()
