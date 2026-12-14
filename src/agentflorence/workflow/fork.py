"""Starts a re-run branch from the checkpoint its source branch had just before one step."""

from collections.abc import Iterator
from itertools import dropwhile
from typing import Any

from langchain_core.runnables import RunnableConfig
from sqlalchemy import select
from sqlalchemy.orm import Session

from agentflorence.core.errors import AgentFlorenceError
from agentflorence.core.graph import STEPS
from agentflorence.storage import models, progress
from agentflorence.storage.queue import lock_branch
from agentflorence.workflow.services import Services


def _thread(thread_id: str) -> RunnableConfig:
    return {"configurable": {"thread_id": thread_id}}


def _starting_at(history: Iterator[Any], checkpoint_id: str) -> Iterator[Any]:
    """Skip what is newer than one checkpoint. History comes newest first."""
    return dropwhile(lambda s: s.config["configurable"]["checkpoint_id"] != checkpoint_id, history)


def _checkpoint(
    services: Services, graph: Any, origin: dict[str, Any], step: str
) -> tuple[dict[str, Any], dict[str, str]]:
    """The newest state whose next node is `step`, and the checkpoint it was read from.

    A re-run has no checkpoints for the steps it reused, so the search goes on in the branch it
    came from, no further than the checkpoint it was taken at: that branch may have moved on."""
    branch_id: str | None = origin["branch_id"]
    until: str | None = None
    while branch_id is not None:
        with services.sessions() as session:
            branch = session.get_one(models.Branch, branch_id)
        history = iter(graph.get_state_history(_thread(branch.thread_id)))  # newest first
        if until is not None:
            history = _starting_at(history, until)
        for snapshot in history:
            if step in snapshot.next:
                checkpoint = snapshot.config["configurable"]["checkpoint_id"]
                return dict(snapshot.values), {"branch_id": branch_id, "checkpoint_id": checkpoint}
        parent = branch.fork or {}
        at = parent.get("at")
        branch_id = at["branch_id"] if at else parent.get("branch_id")
        until = at["checkpoint_id"] if at else None
    raise AgentFlorenceError(f"no checkpoint before {step!r} was found")


def _copy(session: Session, row: Any, **changes: Any) -> Any:
    values = {c.key: getattr(row, c.key) for c in row.__table__.columns if c.key != "id"}
    copied = type(row)(**{**values, **changes})
    session.add(copied)
    session.flush()
    return copied


def _copy_pause(session: Session, pause_id: str, branch_id: str) -> str:
    """A decision already made is carried over, so it is neither asked again nor lost."""
    pause = session.get_one(models.Pause, pause_id)
    copied = _copy(session, pause, branch_id=branch_id)
    approval = session.scalar(select(models.Approval).where(models.Approval.pause_id == pause.id))
    if approval is not None:
        _copy(session, approval, branch_id=branch_id, pause_id=copied.id)
    return str(copied.id)


def _adopt(session: Session, state: dict[str, Any], branch_id: str, step: str) -> dict[str, str]:
    """Give the new branch its own copy of every row the reused state points at."""
    order = STEPS.index(step)
    ids: dict[str, str] = {}

    if order > STEPS.index("angle_pause"):
        angle = session.scalar(
            select(models.Pause).where(
                models.Pause.branch_id == state["branch_id"],
                models.Pause.kind == "angle",
                models.Pause.input_hash == state.get("angles_hash", ""),
            )
        )
        if angle is not None:
            _copy_pause(session, angle.id, branch_id)

    if version_id := state.get("plan_version_id"):
        current = session.get_one(models.PlanVersion, version_id)
        versions = session.scalars(
            select(models.PlanVersion)
            .where(
                models.PlanVersion.branch_id == current.branch_id,
                models.PlanVersion.version <= current.version,
            )
            .order_by(models.PlanVersion.version)
        ).all()
        for version in versions:
            ids[version.id] = _copy(session, version, branch_id=branch_id).id

    # Re-running the approval itself must ask again, so its own answer stays behind. One reopened
    # by a rejected take builds on the answer before it, which holds the chosen voice.
    reopened = step == "approval_pause" and bool(state.get("rejection"))
    if order > STEPS.index("approval_pause") or reopened:
        # Every approval up to the one in use: a choice made earlier, such as the voice,
        # still applies, and the human edits stay on record.
        pause_id = state["approval"]["pause_id"]
        used = session.get_one(models.Pause, pause_id)
        for pause in session.scalars(
            select(models.Pause)
            .where(
                models.Pause.branch_id == used.branch_id,
                models.Pause.kind == "approval",
                models.Pause.created_at <= used.created_at,
            )
            .order_by(models.Pause.created_at)
        ).all():
            ids[pause.id] = _copy_pause(session, pause.id, branch_id)

    if order > STEPS.index("narration"):
        narration = session.get_one(models.Narration, state["narration_id"])
        ids[narration.id] = _copy(
            session,
            narration,
            branch_id=branch_id,
            plan_version_id=ids[narration.plan_version_id],
            approval_pause_id=ids.get(narration.approval_pause_id or ""),
        ).id
    return ids


def _state_for(
    source: dict[str, Any], branch_id: str, step: str, ids: dict[str, str]
) -> dict[str, Any]:
    reopened = step == "approval_pause" and bool(source.get("rejection"))
    state = {**source, "branch_id": branch_id}
    if step != "approval_pause":
        state["rejection"] = ""
    if version_id := state.get("plan_version_id"):
        state["plan_version_id"] = ids[version_id]
    if step == "approval_pause" and not reopened:
        state["approval"] = {}
    elif approval := state.get("approval"):
        state["approval"] = {**approval, "pause_id": ids.get(approval["pause_id"])}
    if narration_id := state.get("narration_id"):
        state["narration_id"] = ids.get(narration_id, "")
    return state


def _record_reused(session: Session, source_id: str, branch_id: str, step: str) -> None:
    """Reused steps keep the times they really ran, so they sit among the copied decisions."""
    source = session.get_one(models.Branch, source_id)
    ran = {r["node"]: r["started"] for r in progress.records(session, source)}
    for name in STEPS[: STEPS.index(step)]:
        at = ran.get(name, models.now())
        session.add(
            models.NodeRun(
                branch_id=branch_id,
                node=name,
                ordinal=1,
                status="reused",
                started_at=at,
                ended_at=at,
            )
        )


def write_checkpoint(graph: Any, thread_id: str, state: dict[str, Any], step: str) -> None:
    graph.update_state(_thread(thread_id), state, as_node=STEPS[STEPS.index(step) - 1])


def seed(services: Services, graph: Any, branch_id: str) -> None:
    """Safe to repeat: rows are copied once, and the state written is the one stored with them,
    even if the source has moved on since."""
    with services.sessions() as session:
        branch = session.get_one(models.Branch, branch_id)
    assert branch.fork is not None
    step: str = branch.fork["step"]
    state = branch.fork.get("state")

    if state is None:
        source, at = _checkpoint(services, graph, branch.fork, step)
        with services.sessions.begin() as session:
            locked = lock_branch(session, branch_id)
            fork = dict(locked.fork or {})
            if "state" not in fork:
                ids = _adopt(session, source, branch_id, step)
                _record_reused(session, fork["branch_id"], branch_id, step)
                fork["state"] = _state_for(source, branch_id, step, ids)
                fork["at"] = at
                locked.fork = fork
            state = fork["state"]
    write_checkpoint(graph, branch.thread_id, state, step)
