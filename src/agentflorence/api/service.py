"""The commands both clients use. They record and queue; the worker does the work."""

import hashlib
import json
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from agentflorence.api.deps import ApiDeps
from agentflorence.core.errors import (
    ConflictError,
    InvalidInputError,
    NotFoundError,
    PriceMissingError,
)
from agentflorence.core.graph import RERUNNABLE, STEPS
from agentflorence.core.plan import Angles, Plan, canonical_json
from agentflorence.core.run_config import (
    ComparisonMode,
    Limits,
    ModelParams,
    RunConfig,
    StepName,
    VoiceSettings,
    run_config_schema,
)
from agentflorence.core.settings import READINESS_TTL
from agentflorence.core.themes import list_themes
from agentflorence.core.voice import VOICE_RANGES, VOICES, voice_model, voice_problems
from agentflorence.observability.aggregate import branch_metrics
from agentflorence.providers.registry import PROVIDER_KEYS, ModelEntry
from agentflorence.storage import models, progress, versions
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


def _reviewer(deps: ApiDeps) -> str:
    return deps.registry.reviewer_for(deps.settings.provider_mode)


def _presence(deps: ApiDeps, session: Session | None = None) -> dict[str, Any]:
    if deps.settings.provider_mode == "mock":
        return {}
    if session is None:
        with deps.sessions() as current:
            return _presence(deps, current)
    row = session.get(models.Readiness, deps.registry.digest)
    if row is None or datetime.now(UTC) - row.updated_at > READINESS_TTL:
        return {}
    return row.present


def _price_problems(deps: ApiDeps, refs: tuple[str, ...]) -> list[str]:
    problems = []
    for ref in refs:
        try:
            at = datetime.now(UTC)
            deps.prices.price_for(ref, at)
            active = deps.prices.highest(ref, at)
        except PriceMissingError as error:
            problems.append(error.message)
            continue
        for currency in sorted({price.currency for price in active} - {"USD"}):
            rate = deps.settings.inr_per_usd if currency == "INR" else None
            if rate is None or not rate.is_finite() or rate <= 0:
                problems.append(f"{ref} needs a positive {currency} exchange rate")
    return problems


def _model_problems(
    deps: ApiDeps,
    entry: ModelEntry,
    present: dict[str, Any],
) -> list[str]:
    if entry.provider == "fake":
        return _price_problems(deps, entry.price_refs)
    if deps.settings.provider_mode != "live":
        return ["Requires live mode"]
    if entry.provider not in PROVIDER_KEYS:
        return [f"Unknown provider {entry.provider}"]
    if entry.provider == "openai_compat" and not entry.endpoint:
        return ["OpenAI-compatible model requires an endpoint"]
    if not entry.key_name or present.get(entry.key_name) is not True:
        return [f"Worker is missing {entry.key_name}"]
    return _price_problems(deps, entry.price_refs)


def models_list(deps: ApiDeps) -> list[dict[str, Any]]:
    present = _presence(deps)
    return [
        {
            "id": entry.id,
            "provider": entry.provider,
            "capabilities": entry.capabilities.model_dump(),
            "ready": not (problems := _model_problems(deps, entry, present)),
            "reason": "; ".join(problems),
            "reviewer": entry.id == _reviewer(deps),
        }
        for entry in deps.registry.entries.values()
    ]


def _model_controls(entry: ModelEntry) -> dict[str, Any]:
    reasons = {
        "anthropic": "Claude uses effort to control thinking.",
        "gemini": "This Gemini model ignores temperature.",
        "deepseek": "Setting temperature disables DeepSeek thinking.",
    }
    return {
        "controls": {
            name: {
                "supported": name in entry.capabilities.params,
                "reason": None
                if name in entry.capabilities.params
                else (
                    reasons.get(entry.provider, "This model does not support temperature.")
                    if name == "temperature"
                    else f"This model does not support {name}."
                ),
            }
            for name in ModelParams.model_fields
        },
        "effort_levels": entry.capabilities.effort_levels,
        "max_output_tokens": entry.max_output_tokens,
    }


def _voice_availability(
    deps: ApiDeps,
    provider: str,
    model: str,
    present: dict[str, Any],
) -> list[str]:
    option = VOICES[provider]
    if option.key is None:
        return _price_problems(deps, ("fake/tts", "fake/stt"))
    if deps.settings.provider_mode != "live":
        return ["Requires live mode"]
    if present.get(option.key) is not True:
        return [f"Worker is missing {option.key}"]
    return _price_problems(deps, (f"{provider}/{model}", f"{provider}/{option.transcriber}"))


def config_schema(deps: ApiDeps) -> dict[str, Any]:
    present = _presence(deps)
    voices = {}
    for provider, option in VOICES.items():
        controls = {
            name: {
                "supported": any(name in names for names in option.models.values()),
                "min": limits[0],
                "max": limits[1],
                "reason": f"This voice model does not support {name}.",
            }
            for name, limits in VOICE_RANGES.items()
        }
        model_options = {
            model: {
                "settings": names,
                "reasons": _voice_availability(deps, provider, model, present),
            }
            for model, names in option.models.items()
        }
        voices[provider] = {
            "default_model": option.default_model,
            "requires_voice_id": provider == "elevenlabs",
            "controls": controls,
            "models": model_options,
        }
    return {
        "schema": run_config_schema(),
        "provider_mode": deps.settings.provider_mode,
        "reviewer": _reviewer(deps),
        "models": {entry.id: _model_controls(entry) for entry in deps.registry.entries.values()},
        "voices": voices,
        "availability": {
            "comparison": "Comparison modes are not available yet",
            "research": "Research is not available yet",
        },
        "defaults": {
            "limits": default_limits(deps).model_dump(mode="json"),
            "shared_limits": default_limits(deps).model_dump(mode="json"),
        },
    }


def _config(deps: ApiDeps, raw: dict[str, Any]) -> RunConfig:
    limits = default_limits(deps).model_dump(mode="json")
    merged = dict(raw)
    for name in ("limits", "shared_limits"):
        supplied = raw.get(name, {})
        if isinstance(supplied, dict):
            merged[name] = {**limits, **supplied}
    try:
        config = RunConfig.model_validate(merged)
    except ValidationError as error:
        detail = "; ".join(e["msg"] for e in error.errors())
        raise InvalidInputError(f"invalid configuration: {detail}") from error
    return config


def _voice_issues(
    deps: ApiDeps,
    voice: VoiceSettings,
    present: dict[str, Any],
) -> list[str]:
    problems = voice_problems(voice)
    if not problems:
        problems = _voice_availability(deps, voice.provider, voice_model(voice), present)
    return problems


def _preflight(deps: ApiDeps, config: RunConfig, *, voice: bool = True) -> dict[str, Any]:
    errors: list[str] = []
    degradations: list[str] = []
    present = _presence(deps)
    reviewer = deps.registry.entry(_reviewer(deps))
    shared_model = config.shared_model if config.mode == ComparisonMode.scene_writer else None
    ids = dict.fromkeys([*config.models, *([shared_model] if shared_model else []), reviewer.id])
    entries: dict[str, ModelEntry] = {}
    for model in ids:
        try:
            entry = deps.registry.entry(model)
        except InvalidInputError as error:
            errors.append(error.message)
            continue
        entries[model] = entry
        errors.extend(f"{model}: {problem}" for problem in _model_problems(deps, entry, present))
        if model in config.models:
            if not entry.capabilities.image_input:
                degradations.append(f"{model}: written diagnostics from {reviewer.id} (assisted)")
            if not entry.capabilities.native_tools:
                degradations.append(f"{model}: validated JSON actions")
        if not entry.capabilities.structured_output:
            degradations.append(
                f"{model}: validated JSON output with one repair for structured steps"
            )
    if not reviewer.capabilities.image_input:
        errors.append("The fixed reviewer must accept images")
    if deps.settings.provider_mode == "live" and reviewer.provider == "fake":
        errors.append("Live mode requires a real reviewer")
    if config.theme not in list_themes(Path(deps.settings.themes_dir)):
        errors.append(f"unknown theme {config.theme!r}")
    if config.mode is not ComparisonMode.single:
        errors.append("comparison modes are not available yet")
    if config.research:
        errors.append("research is not available yet")
    for step, params in config.step_params.items():
        if step == StepName.reviewer:
            candidates = [reviewer.id]
        elif shared_model and step != StepName.scene_writer:
            candidates = [shared_model]
        else:
            candidates = config.models
        for model in candidates:
            if model not in entries:
                continue
            entry = entries[model]
            for name, value in params.model_dump(exclude_none=True).items():
                if name not in entry.capabilities.params:
                    control = _model_controls(entry)["controls"][name]
                    errors.append(f"{step}/{model}: {control['reason']}")
                elif name == "effort" and value not in entry.capabilities.effort_levels:
                    errors.append(f"{step}/{model}: unsupported effort {value}")
                elif name == "max_output_tokens" and value > entry.max_output_tokens:
                    errors.append(
                        f"{step}/{model}: max_output_tokens is at most {entry.max_output_tokens}"
                    )
    if voice:
        errors.extend(_voice_issues(deps, config.voice, present))
    return {"ready": not errors, "errors": errors, "degradations": degradations}


def preflight(deps: ApiDeps, raw: dict[str, Any]) -> dict[str, Any]:
    return _preflight(deps, _config(deps, raw))


def start(deps: ApiDeps, article: str, raw: dict[str, Any]) -> dict[str, str]:
    if not article.strip() or len(article) > MAX_ARTICLE_CHARS:
        raise InvalidInputError(f"the article must have 1 to {MAX_ARTICLE_CHARS} characters")
    config = _config(deps, raw)
    flight = _preflight(deps, config)
    if not flight["ready"]:
        raise InvalidInputError("; ".join(flight["errors"]))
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
                "reviewer": _reviewer(deps),
                "degradations": flight["degradations"],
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


def _approved_voice(session: Session, branch_id: str) -> dict[str, Any] | None:
    """The voice chosen at the latest approval that chose one."""
    previous = session.scalar(
        select(models.Approval)
        .join(models.Pause, models.Pause.id == models.Approval.pause_id)
        .where(
            models.Approval.branch_id == branch_id,
            models.Pause.kind == "approval",
            models.Approval.decision["voice"].is_not(None),
        )
        .order_by(models.Approval.decided_at.desc())
        .limit(1)
    )
    return previous.decision.get("voice") if previous else None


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
        branch = session.get_one(models.Branch, pause.branch_id)
        approved = _approved_voice(session, branch.id)
        payload = {
            "plan": plan.model_dump(mode="json"),
            "plan_version": version.version,
            "word_count": plan.word_count,
            "warnings": plan.warnings(),
            "theme": branch.model_config.get("theme", config["theme"]),
            "voice": approved or config["voice"],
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
    timings = _json_artifact(deps, narration.timings_hash) if narration else {}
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
        "forked_from": {k: branch.fork[k] for k in ("branch_id", "step")} if branch.fork else None,
        "assistance": branch.assistance,
        "limits": branch.limits,
        "turns_used": branch.turns_used,
        "working_ms": branch.working_ms,
        "pauses": [_pause_view(deps, session, p, config) for p in pauses],
        "plan": _json_artifact(deps, plan.artifact_hash) if plan else None,
        "narration": {
            "audio": narration.audio_hash,
            "raw_audio": narration.raw_audio_hash,
            "timings": narration.timings_hash,
            "timing_source": timings.get("source"),
            "provider_timings_discarded": timings.get("provider_timings_discarded", False),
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
                problems = _voice_issues(deps, voice, _presence(deps, session))
                if problems:
                    raise InvalidInputError("; ".join(problems))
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
        if theme := accepted.get("theme"):
            branch.model_config = {**branch.model_config, "theme": theme}
            experiment = session.get_one(models.Experiment, branch.experiment_id)
            experiment.provenance = {
                **experiment.provenance,
                "theme": theme,
                "theme_version": list_themes(Path(deps.settings.themes_dir))[theme],
            }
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


def rerun(deps: ApiDeps, branch_id: str, step: str) -> dict[str, str]:
    """Queue a new branch that starts at `step` from the source branch's checkpoint. The source
    is left as it was, and the worker does the copying, since only it may read the graph."""
    if step not in RERUNNABLE:
        raise InvalidInputError(f"a branch cannot be re-run from {step!r}")
    with deps.sessions() as session:
        source = session.get(models.Branch, branch_id)
        if source is None:
            raise NotFoundError("no such branch")
        experiment = session.get_one(models.Experiment, source.experiment_id)
        approved = _approved_voice(session, branch_id)
    # Checked as the new branch will run: with its theme, and the voice if one is still to be used.
    order = STEPS.index(step)
    settings = dict(experiment.run_config)
    if theme := source.model_config.get("theme"):
        settings["theme"] = theme
    if approved and order > STEPS.index("approval_pause"):
        settings["voice"] = approved
    # Rendering and delivery call no model or voice, so there is nothing to be ready for.
    if step != "render":
        flight = _preflight(
            deps, RunConfig.model_validate(settings), voice=order <= STEPS.index("narration")
        )
        if not flight["ready"]:
            raise InvalidInputError("; ".join(flight["errors"]))

    with deps.sessions.begin() as session:
        # Branch, then run: the order a decision takes them in. Holding the run keeps two
        # re-runs from taking the same repetition number.
        source = _locked_branch(session, branch_id)
        session.get_one(models.Experiment, experiment.id, with_for_update={"key_share": True})
        busy = session.scalar(
            select(models.Job.id).where(
                models.Job.branch_id == branch_id, models.Job.status.in_(("queued", "running"))
            )
        )
        if source.status in {"queued", "running"} or busy is not None:
            raise ConflictError("wait for the branch to stop, or cancel it, before re-running")
        reached = {STEPS.index(r["node"]) for r in progress.records(session, source)}
        if step != "ingest" and STEPS.index(step) > max(reached, default=-1):
            raise ConflictError(f"the branch has not reached {step!r}")
        repetition = max(
            b.repetition for b in branches_of(session, experiment.id) if b.kind == source.kind
        )
        carried = STEPS.index(step) > STEPS.index("scene")
        branch = models.Branch(
            experiment_id=experiment.id,
            kind=source.kind,
            model_config=dict(source.model_config),
            repetition=repetition + 1,
            run_order=source.run_order,
            thread_id=uuid.uuid4().hex,
            status="queued",
            limits=dict(source.limits),
            # Help the reused scene had stays on record beside the new branch's figures.
            assistance=dict(source.assistance) if carried else {},
            fork={"branch_id": source.id, "step": step},
        )
        session.add(branch)
        session.flush()
        set_status(session, branch, "queued")
        enqueue(session, experiment.id, branch.id)
        return {"run_id": experiment.id, "branch_id": branch.id}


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
