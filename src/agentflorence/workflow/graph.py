"""One graph with two parts. Which parts a branch runs depends on the comparison mode."""

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from itertools import pairwise
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import ChannelVersions, Checkpoint, CheckpointMetadata
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from psycopg import Connection
from psycopg.rows import DictRow, dict_row
from sqlalchemy.orm import Session, sessionmaker

from agentflorence.storage.queue import guard_checkpoint
from agentflorence.workflow.state import RunState

# LangGraph's node overloads do not accept a plain Callable alias.
Node = Any

UPSTREAM = (
    "ingest",
    "angles",
    "angle_pause",
    "research",
    "research_pause",
    "plan",
    "critique",
    "approval_pause",
    "narration",
)
PRODUCTION = ("scene", "review", "render", "deliver")


class FencedSaver(PostgresSaver):
    def __init__(self, connection: Connection[DictRow], sessions: sessionmaker[Session]) -> None:
        super().__init__(connection)
        self._sessions = sessions

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        with self._sessions.begin() as session:
            guard_checkpoint(session)
            return super().put(config, checkpoint, metadata, new_versions)

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        with self._sessions.begin() as session:
            guard_checkpoint(session)
            super().put_writes(config, writes, task_id, task_path)


@contextmanager
def checkpointer(url: str, sessions: sessionmaker[Session]) -> Iterator[PostgresSaver]:
    """The checkpointer's own connection needs autocommit and dictionary rows."""
    plain = url.replace("postgresql+psycopg://", "postgresql://")
    with Connection.connect(
        plain, autocommit=True, prepare_threshold=0, row_factory=dict_row
    ) as connection:
        saver = FencedSaver(connection, sessions)
        saver.setup()
        yield saver


def _start(state: RunState) -> str:
    return "scene" if state.get("parts") == "production" else "ingest"


def _after_narration(state: RunState) -> str:
    if state.get("rejection"):
        return "approval_pause"
    return END if state.get("parts") == "upstream" else "scene"


def build_graph(nodes: Mapping[str, Node], saver: PostgresSaver) -> Any:
    graph = StateGraph(RunState)
    for name in (*UPSTREAM, *PRODUCTION):
        graph.add_node(name, nodes[name])
    graph.add_conditional_edges(START, _start, ["ingest", "scene"])
    for source, target in pairwise(UPSTREAM):
        graph.add_edge(source, target)
    graph.add_conditional_edges("narration", _after_narration, ["approval_pause", "scene", END])
    for source, target in pairwise(PRODUCTION):
        graph.add_edge(source, target)
    graph.add_edge(PRODUCTION[-1], END)
    return graph.compile(checkpointer=saver)
