"""Scene, review, render and delivery for one branch."""

import json
import math
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from agentflorence.core.errors import AgentFlorenceError
from agentflorence.core.money import Money
from agentflorence.core.plan import canonical_json
from agentflorence.core.usage import UsageLine
from agentflorence.observability.paid_call import CallContext, Outcome, PaidCall
from agentflorence.observability.spans import Span
from agentflorence.storage import models
from agentflorence.storage.versions import frozen_narration
from agentflorence.workflow.context import BranchContext, load_branch, version_of
from agentflorence.workflow.services import Services
from agentflorence.workflow.state import RunState

FPS = 30
RENDER_DEADLINE_S = 600.0


def narration_of(services: Services, branch: BranchContext) -> models.Narration:
    with services.sessions() as session:
        row = frozen_narration(session, branch.experiment_id, branch.branch_id)
    if row is None:
        raise AgentFlorenceError("there is no frozen narration to render")
    return row


def render_job(
    services: Services,
    branch: BranchContext,
    span: Span,
    manifest: dict[str, Any],
    inputs: list[str],
    *,
    turn: int = 0,
    operation: int = 0,
) -> dict[str, Any]:
    """Run one renderer job, journaled. Outputs are copied into the artifact store."""
    context = CallContext(
        branch_id=branch.branch_id,
        attempt_id=span.attempt_id,
        step=span.step,
        input_version=version_of(manifest),
        turn=turn,
        operation=operation,
        correlation_id=span.correlation_id,
    )

    def invoke() -> Outcome:
        for digest in inputs:
            services.renderer.upload(services.artifacts.get(digest))
        job = services.renderer.run_job(manifest, RENDER_DEADLINE_S)
        outputs: dict[str, Any] = {}
        produced = job.get("artifacts", {})
        if "video" in produced:
            outputs["video"] = services.artifacts.put(
                services.renderer.fetch(produced["video"]), "video/mp4"
            )
        if "stills" in produced:
            outputs["stills"] = [
                services.artifacts.put(services.renderer.fetch(d), "image/png")
                for d in produced["stills"]
            ]
        result = {
            "status": job["status"],
            "artifacts": outputs,
            "report": job.get("report") or {"passed": False, "gates": []},
            "errors": job.get("errors", []),
            "engine_digest": job.get("engine_digest"),
            "timings": job.get("timings", {}),
        }
        return Outcome(
            response=json.dumps(result).encode(),
            usage=[(UsageLine(model="renderer"), None)],
        )

    response = services.paid.call(
        PaidCall(
            context=context,
            kind="render",
            provider="renderer",
            model="renderer",
            request=canonical_json(manifest),
            quote=Money(Decimal(0)),
            repeatable=True,
        ),
        invoke,
    )
    result: dict[str, Any] = json.loads(response)
    return result


def scene(services: Services, state: RunState) -> dict[str, Any]:
    return {}


def review(services: Services, state: RunState) -> dict[str, Any]:
    return {}


def render(services: Services, state: RunState) -> dict[str, Any]:
    branch = load_branch(services, state["branch_id"])
    narration = narration_of(services, branch)
    duration = json.loads(services.artifacts.get(narration.timings_hash))["duration"]
    manifest = {
        "kind": "video",
        "fixture": True,
        "timings": narration.timings_hash,
        "audio": narration.audio_hash,
        "theme": branch.config.theme,
        "fps": FPS,
        "frames": math.ceil(duration * FPS),
    }
    with services.spans.attempt(branch.branch_id, "render") as span:
        result = render_job(
            services, branch, span, manifest, [narration.timings_hash, narration.audio_hash]
        )
        if result["status"] != "done" or "video" not in result["artifacts"]:
            raise AgentFlorenceError(f"render failed: {'; '.join(result['errors'])[:500]}")
    return {
        "video_hash": result["artifacts"]["video"],
        "engine_digest": result["engine_digest"] or "",
    }


def deliver(services: Services, state: RunState) -> dict[str, Any]:
    branch = load_branch(services, state["branch_id"])
    narration = narration_of(services, branch)
    with services.sessions.begin() as session:
        experiment = session.get_one(models.Experiment, branch.experiment_id)
        existing = session.scalar(
            select(models.Video).where(models.Video.branch_id == branch.branch_id)
        )
        if existing is None:
            session.add(
                models.Video(
                    branch_id=branch.branch_id,
                    artifact_hash=state["video_hash"],
                    narration_id=narration.id,
                    provenance={
                        **experiment.provenance,
                        "model": branch.model,
                        "engine_digest": state.get("engine_digest", ""),
                    },
                )
            )
    return {}
