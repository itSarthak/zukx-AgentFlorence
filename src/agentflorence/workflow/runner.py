"""Advances one branch's graph thread from wherever its last checkpoint left it."""

from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.types import Command
from sqlalchemy import select

from agentflorence.observability.mlflow_export import MlflowSink, Sink, export_run
from agentflorence.storage import models
from agentflorence.storage.queue import Claim, lock_branch
from agentflorence.workflow import interrupts
from agentflorence.workflow.graph import build_graph
from agentflorence.workflow.nodes import narration, production, upstream
from agentflorence.workflow.services import Services
from agentflorence.workflow.state import Parts, RunState
from agentflorence.workflow.worker import Result, Worker


def _nodes(services: Services) -> dict[str, Any]:
    def verify_owner(state: RunState) -> None:
        with services.sessions.begin() as session:
            lock_branch(session, state["branch_id"])

    def plain(function: Any) -> Any:
        def node(state: RunState) -> Any:
            verify_owner(state)
            return function(services, state)

        return node

    def pausing(function: Any) -> Any:
        # LangGraph passes the config to a node whose signature asks for it by name.
        def node(state: RunState, config: RunnableConfig) -> Any:
            verify_owner(state)
            return function(services, state, config)

        return node

    def nothing(state: RunState) -> dict[str, Any]:
        verify_owner(state)
        return {}

    return {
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
        if not snapshot.values:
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
