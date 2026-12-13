"""Pause nodes. They do no paid work, because LangGraph re-runs a node when it resumes."""

import hashlib
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt
from sqlalchemy import select

from agentflorence.core.plan import Angles, canonical_json
from agentflorence.storage import models
from agentflorence.storage.queue import lock_branch
from agentflorence.storage.versions import add_plan_version
from agentflorence.workflow.services import Services
from agentflorence.workflow.state import RunState


def wait_for_decision(
    services: Services,
    branch_id: str,
    kind: str,
    input_hash: str,
    config: RunnableConfig,
    reason: str | None = None,
) -> dict[str, Any]:
    """Record the pause once, then stop until the user's decision is supplied."""
    checkpoint = config.get("configurable", {}).get("checkpoint_id")
    with services.sessions.begin() as session:
        lock_branch(session, branch_id)
        pause = session.scalar(
            select(models.Pause).where(
                models.Pause.branch_id == branch_id,
                models.Pause.kind == kind,
                models.Pause.input_hash == input_hash,
            )
        )
        if pause is None:
            pause = models.Pause(
                branch_id=branch_id,
                kind=kind,
                input_hash=input_hash,
                checkpoint_id=checkpoint,
                reason=reason,
            )
            session.add(pause)
            session.flush()
        pause_id = pause.id
    decision: dict[str, Any] = interrupt({"pause_id": pause_id})
    return decision


def angle_pause(services: Services, state: RunState, config: RunnableConfig) -> dict[str, Any]:
    decision = wait_for_decision(
        services, state["branch_id"], "angle", state["angles_hash"], config
    )
    if decision.get("text"):
        return {"angle": decision["text"]}
    angles = Angles.model_validate_json(services.artifacts.get(state["angles_hash"]))
    return {"angle": angles.angles[decision["index"]].idea}


def approval_pause(services: Services, state: RunState, config: RunnableConfig) -> dict[str, Any]:
    branch_id = state["branch_id"]
    with services.sessions() as session:
        plan = session.get_one(models.PlanVersion, state["plan_version_id"])
    # A rejected narration reopens approval, so the reason is part of what is being approved.
    approval = state.get("approval", {})
    rejecting = state.get("rejection")
    identity = [plan.artifact_hash, rejecting or ""]
    if rejecting:
        # Identical failures still need distinct pauses, each accepting one decision.
        identity.append(approval["pause_id"])
    approving = canonical_json(identity)
    input_hash = hashlib.sha256(approving).hexdigest()
    decision = wait_for_decision(
        services, branch_id, "approval", input_hash, config, state.get("rejection") or None
    )
    plan_version_id = state["plan_version_id"]
    if decision.get("plan"):
        digest = services.artifacts.put(canonical_json(decision["plan"]), "application/json")
        with services.sessions.begin() as session:
            lock_branch(session, branch_id)
            plan_version_id = add_plan_version(session, branch_id, digest, "user").id
    return {
        "plan_version_id": plan_version_id,
        "approval": {
            "pause_id": decision["pause_id"],
            "theme": decision.get("theme") or approval.get("theme"),
            "voice": decision.get("voice") or approval.get("voice"),
        },
        "rejection": "",
    }
