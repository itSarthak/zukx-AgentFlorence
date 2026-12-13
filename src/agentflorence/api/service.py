"""The commands both clients use. They record and queue; the worker does the work."""

import hashlib
import json
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from agentflorence.api.deps import ApiDeps
from agentflorence.core.errors import ConflictError, InvalidInputError, NotFoundError
from agentflorence.core.plan import Angles, Plan, canonical_json
from agentflorence.core.run_config import (
    ComparisonMode,
    Limits,
    RunConfig,
    VoiceSettings,
    run_config_schema,
)
from agentflorence.core.themes import list_themes
from agentflorence.observability.aggregate import branch_metrics
from agentflorence.storage import models, versions
from agentflorence.storage.ledger import authorize_failed, authorize_unknown, blocked_call
from agentflorence.storage.queue import enqueue
from agentflorence.storage.status import set_status

MAX_ARTICLE_CHARS = 50_000
MAX_ANGLE_CHARS = 500


def default_limits(deps: ApiDeps) -> Limits:
    s = deps.settings
    return Limits(
        max_cost_usd=s.default_max_cost_usd,
        max_turns=s.default_max_turns,
        max_minutes=s.default_max_minutes,
        review_rounds=s.default_review_rounds,
        gate_retries=s.default_gate_retries,
    )


def themes(deps: ApiDeps) -> list[dict[str, Any]]:
    found = list_themes(Path(deps.settings.themes_dir))
    return [{"name": n, "version": v, "ready": True} for n, v in found.items()]


def models_list(deps: ApiDeps) -> list[dict[str, Any]]:
    return [
        {
            "id": entry.id,
            "provider": entry.provider,
            "capabilities": entry.capabilities.model_dump(),
            "ready": entry.provider == "fake",
            "reviewer": entry.id == deps.registry.reviewer,
        }
        for entry in deps.registry.entries.values()
    ]


def config_schema(deps: ApiDeps) -> dict[str, Any]:
    return {
        "schema": run_config_schema(),
        "defaults": {
            "limits": default_limits(deps).model_dump(mode="json"),
            "shared_limits": default_limits(deps).model_dump(mode="json"),
        },
    }


def _config(deps: ApiDeps, raw: dict[str, Any]) -> RunConfig:
    limits = default_limits(deps).model_dump(mode="json")
    try:
        config = RunConfig.model_validate(
            {
                **raw,
                "limits": {**limits, **raw.get("limits", {})},
                "shared_limits": {**limits, **raw.get("shared_limits", {})},
            }
        )
    except ValidationError as error:
        detail = "; ".join(e["msg"] for e in error.errors())
        raise InvalidInputError(f"invalid configuration: {detail}") from error
    return config


def _check_runnable(deps: ApiDeps, config: RunConfig) -> None:
    for model in [*config.models, config.shared_model or config.models[0]]:
        deps.registry.entry(model)
    if config.theme not in list_themes(Path(deps.settings.themes_dir)):
        raise InvalidInputError(f"unknown theme {config.theme!r}")
    if config.mode is not ComparisonMode.single:
        raise InvalidInputError("comparison modes are not available yet")
    if config.research:
        raise InvalidInputError("research is not available yet")
    if config.voice.provider != "fake":
        raise InvalidInputError("only the stand-in voice is available in this version")


def start(deps: ApiDeps, article: str, raw: dict[str, Any]) -> dict[str, str]:
    if not article.strip() or len(article) > MAX_ARTICLE_CHARS:
        raise InvalidInputError(f"the article must have 1 to {MAX_ARTICLE_CHARS} characters")
    config = _config(deps, raw)
    _check_runnable(deps, config)
    article_hash = deps.artifacts.put(article.encode(), "text/markdown; charset=utf-8")
    title = config.title or article.strip().splitlines()[0].lstrip("# ")[:80]
    with deps.sessions.begin() as session:
        experiment = models.Experiment(
            article_hash=article_hash,
            title=title,
            mode=config.mode.value,
            run_config=config.model_dump(mode="json"),
            provenance={
                "models": config.models,
                "shared_model": config.shared_model,
                "reviewer": deps.registry.reviewer,
                "registry": deps.registry.digest,
                "params": config.model_dump(mode="json")["step_params"],
                "prompts": deps.prompts.versions(config.prompts),
                "theme": config.theme,
                "theme_version": list_themes(Path(deps.settings.themes_dir))[config.theme],
                "price_list": deps.prices.version,
            },
        )
        session.add(experiment)
        session.flush()
        branch = models.Branch(
            experiment_id=experiment.id,
            kind="branch",
            model_config={"model": config.models[0]},
            repetition=1,
            run_order=0,
            thread_id=uuid.uuid4().hex,
            status="queued",
            limits=config.limits.model_dump(mode="json"),
        )
        session.add(branch)
        session.flush()
        set_status(session, branch, "queued")
        enqueue(session, experiment.id, branch.id)
        return {"id": experiment.id}


def run_status(statuses: Iterable[str]) -> str:
    found = list(statuses)
    for status in ("running", "queued", "waiting", "blocked_unknown_call"):
        if status in found:
            return status
    if found and all(s == "delivered" for s in found):
        return "delivered"
    return next((s for s in found if s != "delivered"), "queued")


def branches_of(session: Session, experiment_id: str) -> list[models.Branch]:
    return list(
        session.scalars(
            select(models.Branch)
            .where(models.Branch.experiment_id == experiment_id)
            .order_by(models.Branch.run_order, models.Branch.created_at, models.Branch.id)
        )
    )


def _json_artifact(deps: ApiDeps, digest: str) -> Any:
    return json.loads(deps.artifacts.get(digest))


def _pause_view(
    deps: ApiDeps, session: Session, pause: models.Pause, config: dict[str, Any]
) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    if pause.status == "open" and pause.kind == "angle":
        payload = _json_artifact(deps, pause.input_hash)
    if pause.status == "open" and pause.kind == "approval":
        version = versions.latest_plan(session, pause.branch_id)
        assert version is not None
        plan = Plan.model_validate(_json_artifact(deps, version.artifact_hash))
        payload = {
            "plan": plan.model_dump(mode="json"),
            "plan_version": version.version,
            "word_count": plan.word_count,
            "warnings": plan.warnings(),
            "theme": config["theme"],
            "voice": config["voice"],
        }
    return {
        "id": pause.id,
        "kind": pause.kind,
        "status": pause.status,
        "input_hash": pause.input_hash,
        "reason": pause.reason,
        "payload": payload,
    }


def _branch_view(
    deps: ApiDeps, session: Session, branch: models.Branch, config: dict[str, Any]
) -> dict[str, Any]:
    steps, totals = branch_metrics(session, branch.id)
    pauses = session.scalars(
        select(models.Pause)
        .where(models.Pause.branch_id == branch.id)
        .order_by(models.Pause.created_at)
    )
    video = session.scalar(select(models.Video).where(models.Video.branch_id == branch.id))
    narration = versions.frozen_narration(session, branch.experiment_id, branch.id)
    plan = versions.latest_plan(session, branch.id)
    return {
        "id": branch.id,
        "kind": branch.kind,
        "model": branch.model_config["model"],
        "repetition": branch.repetition,
        "status": branch.status,
        "stop_reason": branch.stop_reason,
        "blocked_call_id": blocked_call(session, branch.id)
        if branch.status == "blocked_unknown_call"
        else None,
        "rating": branch.rating,
        "rating_note": branch.rating_note,
        "assistance": branch.assistance,
        "limits": branch.limits,
        "turns_used": branch.turns_used,
        "working_ms": branch.working_ms,
        "pauses": [_pause_view(deps, session, p, config) for p in pauses],
        "plan": _json_artifact(deps, plan.artifact_hash) if plan else None,
        "narration": {
            "audio": narration.audio_hash,
            "duration_s": float(narration.duration_s),
            "version": narration.version,
        }
        if narration
        else None,
        "video": {"hash": video.artifact_hash, "provenance": video.provenance} if video else None,
        "gates": _gates(session, branch.id),
        "findings": _findings(session, branch.id),
        "steps": steps,
        "totals": totals,
    }


def _gates(session: Session, branch_id: str) -> list[dict[str, Any]]:
    rows = session.execute(
        select(models.GateResult, models.Attempt.step)
        .join(models.Attempt, models.Attempt.id == models.GateResult.attempt_id)
        .where(models.Attempt.branch_id == branch_id)
        .order_by(models.GateResult.created_at, models.GateResult.gate)
    )
    return [
        {
            "gate": row.gate,
            "step": step,
            "passed": row.passed,
            "problems": [p.get("message", str(p)) for p in row.detail.get("problems", [])],
            "frame": row.detail.get("frame_artifact"),
        }
        for row, step in rows
    ]


def _findings(session: Session, branch_id: str) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(models.ReviewFinding)
        .join(models.Attempt, models.Attempt.id == models.ReviewFinding.attempt_id)
        .where(models.Attempt.branch_id == branch_id)
        .order_by(models.ReviewFinding.round, models.ReviewFinding.id)
    )
    return [
        {
            "round": f.round,
            "severity": f.severity,
            "text": f.text,
            "frame": f.frame,
            "resolved": f.resolved,
        }
        for f in rows
    ]


def inspect(deps: ApiDeps, run_id: str) -> dict[str, Any]:
    with deps.sessions() as session:
        experiment = session.get(models.Experiment, run_id)
        if experiment is None:
            raise NotFoundError("no such run")
        branches = branches_of(session, experiment.id)
        return {
            "id": experiment.id,
            "title": experiment.title,
            "mode": experiment.mode,
            "created_at": experiment.created_at.isoformat(),
            "article_hash": experiment.article_hash,
            "config": experiment.run_config,
            "provenance": experiment.provenance,
            "status": run_status(b.status for b in branches),
            "branches": [_branch_view(deps, session, b, experiment.run_config) for b in branches],
        }


def _check_decision(
    deps: ApiDeps, session: Session, pause: models.Pause, decision: str, edits: dict[str, Any]
) -> dict[str, Any]:
    """Validate a decision against what was shown, and keep only the recognised fields."""
    if pause.kind == "angle":
        angles = Angles.model_validate(_json_artifact(deps, pause.input_hash))
        index, custom = edits.get("index"), edits.get("text")
        if decision != "choose" or (index is None) == (custom is None):
            raise InvalidInputError("choose exactly one of an angle index or edited text")
        if custom is not None:
            if not str(custom).strip() or len(str(custom)) > MAX_ANGLE_CHARS:
                raise InvalidInputError(f"the angle needs 1 to {MAX_ANGLE_CHARS} characters")
            return {"text": str(custom).strip()}
        if not isinstance(index, int) or not 0 <= index < len(angles.angles):
            raise InvalidInputError("there is no angle with that index")
        return {"index": index}
    if pause.kind == "approval":
        if decision != "approve" or set(edits) - {"plan", "theme", "voice"}:
            raise InvalidInputError("approval accepts edits to plan, theme and voice only")
        result: dict[str, Any] = {}
        try:
            if edits.get("plan") is not None:
                result["plan"] = Plan.model_validate(edits["plan"]).model_dump(mode="json")
            if edits.get("voice") is not None:
                voice = VoiceSettings.model_validate(edits["voice"])
                if voice.provider != "fake":
                    raise InvalidInputError("only the stand-in voice is available")
                result["voice"] = voice.model_dump(mode="json")
        except ValidationError as error:
            raise InvalidInputError("the edited plan or voice is not valid") from error
        if edits.get("theme") is not None:
            if edits["theme"] not in list_themes(Path(deps.settings.themes_dir)):
                raise InvalidInputError("unknown theme")
            result["theme"] = edits["theme"]
        return result
    raise InvalidInputError(f"unsupported pause {pause.kind!r}")


def decide(
    deps: ApiDeps,
    pause_id: str,
    *,
    input_hash: str,
    decision: str,
    edits: dict[str, Any],
    client: str,
) -> dict[str, str]:
    """Apply one decision to one pause. A repeat returns the first result; anything else is 409."""
    requested = hashlib.sha256(canonical_json([input_hash, decision, edits])).hexdigest()
    with deps.sessions.begin() as session:
        pause = session.get(models.Pause, pause_id, with_for_update=True)
        if pause is None:
            raise NotFoundError("no such pause")
        result = {"pause_id": pause.id, "branch_id": pause.branch_id, "status": "accepted"}
        previous = session.scalar(
            select(models.Approval).where(models.Approval.pause_id == pause.id)
        )
        if previous is not None:
            if previous.decision_hash == requested:
                return result
            raise ConflictError("this pause already has a different decision")
        if pause.status != "open" or input_hash != pause.input_hash:
            raise ConflictError("the content changed since it was shown; reload and decide again")
        accepted = _check_decision(deps, session, pause, decision, edits)
        branch = session.get_one(models.Branch, pause.branch_id, with_for_update=True)
        if branch.status not in {"running", "waiting"}:
            raise ConflictError("resume the branch before deciding on this pause")
        edit_hash = hashlib.sha256(canonical_json(accepted)).hexdigest() if accepted else None
        session.add(
            models.Approval(
                experiment_id=branch.experiment_id,
                branch_id=branch.id,
                pause_id=pause.id,
                checkpoint_id=pause.checkpoint_id,
                artifact_hash=pause.input_hash,
                decision=accepted,
                decision_hash=requested,
                edit_hash=edit_hash,
                client=client if client in ("web", "notebook") else "web",
            )
        )
        pause.status = "resolved"
        pause.resolved_at = models.now()
        set_status(session, branch, "queued")
        enqueue(session, branch.experiment_id, branch.id)
        return result


def _locked_branch(session: Session, branch_id: str) -> models.Branch:
    branch = session.get(models.Branch, branch_id, with_for_update=True)
    if branch is None:
        raise NotFoundError("no such branch")
    return branch


def cancel(deps: ApiDeps, branch_id: str) -> dict[str, str]:
    with deps.sessions.begin() as session:
        branch = _locked_branch(session, branch_id)
        if branch.status == "cancelled":
            return {"branch_id": branch_id, "status": branch.status}
        if branch.status not in {"queued", "running", "waiting", "blocked_unknown_call"}:
            raise ConflictError("the branch cannot be cancelled in its current state")
        job = session.scalar(
            select(models.Job)
            .where(models.Job.branch_id == branch_id, models.Job.status.in_(("queued", "running")))
            .with_for_update()
        )
        if job is not None:
            if job.status == "queued":
                job.status = "done"
            else:
                job.cancel_requested = True
        set_status(session, branch, "cancelled")
        return {"branch_id": branch_id, "status": branch.status}


def _requeue(session: Session, branch: models.Branch) -> dict[str, str]:
    set_status(session, branch, "queued")
    enqueue(session, branch.experiment_id, branch.id)
    return {"branch_id": branch.id, "status": branch.status}


def resume(deps: ApiDeps, branch_id: str) -> dict[str, str]:
    with deps.sessions.begin() as session:
        branch = _locked_branch(session, branch_id)
        if branch.status == "queued":
            return {"branch_id": branch_id, "status": branch.status}
        if branch.status not in {"cancelled", "failed"}:
            raise ConflictError("only a cancelled or failed branch can be resumed")
        if branch.status == "failed":
            authorize_failed(session, branch.id)
        return _requeue(session, branch)


def authorize_retry(deps: ApiDeps, call_id: str) -> dict[str, str]:
    with deps.sessions.begin() as session:
        call = session.get(models.Call, call_id)
        if call is None:
            raise NotFoundError("no such call")
        branch = _locked_branch(session, call.branch_id)
        session.refresh(call)
        if call.retry_authorized:
            return {"branch_id": branch.id, "status": branch.status}
        if branch.status != "blocked_unknown_call" or blocked_call(session, branch.id) != call_id:
            raise ConflictError("the call is not awaiting retry authorization")
        authorize_unknown(branch, call)
        return _requeue(session, branch)


def rate(deps: ApiDeps, branch_id: str, rating: int, note: str) -> dict[str, Any]:
    if not 1 <= rating <= 5:
        raise InvalidInputError("a rating is 1 to 5")
    with deps.sessions.begin() as session:
        branch = session.get(models.Branch, branch_id, with_for_update=True)
        if branch is None:
            raise NotFoundError("no such branch")
        if branch.status != "delivered":
            raise ConflictError("only a delivered video can be rated")
        branch.rating, branch.rating_note = rating, note[:2000]
        return {"branch_id": branch.id, "rating": rating, "note": branch.rating_note}


def events(deps: ApiDeps, run_id: str | None, after: int) -> list[dict[str, Any]]:
    query = select(models.Event).where(models.Event.id > after).order_by(models.Event.id)
    if run_id:
        query = query.where(models.Event.experiment_id == run_id)
    with deps.sessions() as session:
        return [
            {
                "id": e.id,
                "run_id": e.experiment_id,
                "branch_id": e.branch_id,
                "status": e.status,
                "at": e.at.isoformat(),
            }
            for e in session.scalars(query.limit(500))
        ]
