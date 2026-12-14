"""Advances one branch's graph thread from wherever its last checkpoint left it."""

from collections.abc import Callable
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.errors import GraphInterrupt
from langgraph.types import Command
from sqlalchemy import select

from agentflorence.core.errors import AgentFlorenceError
from agentflorence.observability.logging import redact
from agentflorence.observability.mlflow_export import MlflowSink, Sink, export_run
from agentflorence.storage import models, progress
from agentflorence.storage.queue import CancelledError, Claim, LeaseLostError, lock_branch
from agentflorence.workflow import fork, interrupts
from agentflorence.workflow.graph import build_graph
from agentflorence.workflow.nodes import narration, production, upstream
from agentflorence.workflow.services import Services
from agentflorence.workflow.state import Parts, RunState
from agentflorence.workflow.worker import Result, Worker


def _nodes(services: Services) -> dict[str, Any]:
    def tracked(name: str, body: Callable[[RunState, RunnableConfig], Any]) -> Any:
        # LangGraph passes the config to a node whose signature asks for it by name.
        def node(state: RunState, config: RunnableConfig) -> Any:
            branch_id = state["branch_id"]
            with services.sessions.begin() as session:
                lock_branch(session, branch_id)  # stops a worker that no longer owns the branch
                row_id = progress.enter(session, branch_id, name)

            def leave(status: str, error: str | None = None) -> None:
                with services.sessions.begin() as session:
                    lock_branch(session, branch_id, allow_cancelled=True)
                    progress.leave(session, row_id, status, error)

            try:
                result = body(state, config)
            except GraphInterrupt:
                leave("waiting")
                raise
            except CancelledError:
                leave("cancelled")
                raise
            except LeaseLostError:
                raise
            except Exception as error:
                leave(
                    "failed",
                    redact(error.message)
                    if isinstance(error, AgentFlorenceError)
                    else f"internal error ({type(error).__name__})",
                )
                raise
            leave("succeeded")
            return result

        return node

    def plain(function: Any) -> Any:
        return lambda state, config: function(services, state)

    def pausing(function: Any) -> Any:
        return lambda state, config: function(services, state, config)

    def nothing(state: RunState, config: RunnableConfig) -> dict[str, Any]:
        return {}

    bodies = {
        "ingest": plain(upstream.ingest),
        "angles": plain(upstream.angles),
        "angle_pause": pausing(interrupts.angle_pause),
        "research": nothing,
        "research_pause": nothing,
        "plan": plain(upstream.plan),
        "critique": plain(upstream.critique),
        "approval_pause": pausing(interrupts.approval_pause),
        "narration": plain(narration.narration),
        "scene": plain(production.scene),
        "review": plain(production.review),
        "render": plain(production.render),
        "deliver": plain(production.deliver),
    }
    return {name: tracked(name, body) for name, body in bodies.items()}


def parts_for(mode: str, kind: str) -> Parts:
    if kind == "shared":
        return "upstream"
    return "production" if mode == "scene_writer" else "full"


class Runner:
    def __init__(self, services: Services) -> None:
        self.services = services
        self.graph = build_graph(_nodes(services), services.saver)

    def advance(self, branch_id: str) -> Result:
        with self.services.sessions() as session:
            branch = session.get_one(models.Branch, branch_id)
            experiment = session.get_one(models.Experiment, branch.experiment_id)
        config: RunnableConfig = {"configurable": {"thread_id": branch.thread_id}}
        snapshot = self.graph.get_state(config)
        payload: Any = None
        if not snapshot.values and branch.fork and branch.fork["step"] != "ingest":
            fork.seed(self.services, self.graph, branch.id)
            snapshot = self.graph.get_state(config)
        elif not snapshot.values:
            payload = RunState(
                experiment_id=experiment.id,
                branch_id=branch.id,
                parts=parts_for(experiment.mode, branch.kind),
            )
        waiting = self._pause_ids(snapshot)
        resumed: set[str] = set()
        while True:
            if waiting:
                pause_id = waiting[0]
                decision = self._decision(pause_id)
                if decision is None or pause_id in resumed:
                    return "waiting"
                resumed.add(pause_id)
                payload = Command(resume=decision)
            self.graph.invoke(payload, config, durability="sync")
            waiting = self._pause_ids(self.graph.get_state(config))
            if not waiting:
                break
            # The decision may have committed before the worker checkpointed the pause.
        return "done" if branch.kind == "shared" else "delivered"

    @staticmethod
    def _pause_ids(snapshot: Any) -> list[str]:
        return [i.value["pause_id"] for task in snapshot.tasks for i in task.interrupts]

    def _decision(self, pause_id: str) -> dict[str, Any] | None:
        with self.services.sessions() as session:
            approval = session.scalar(
                select(models.Approval).where(models.Approval.pause_id == pause_id)
            )
        return {**approval.decision, "pause_id": pause_id} if approval else None


def make_worker(services: Services, sink: Sink | None = None) -> Worker:
    if sink is None and services.settings.mlflow_url:
        sink = MlflowSink(services.settings.mlflow_url)

    def export(claim: Claim) -> None:
        if sink is not None:
            export_run(services.sessions, sink, claim.experiment_id, claim.branch_id)

    return Worker(services.sessions, Runner(services).advance, ended=export)
