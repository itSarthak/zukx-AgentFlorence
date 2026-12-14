"""The feed both clients read: steps, calls, gates and decisions, one item each."""

import json
from typing import Any

import pytest
from sqlalchemy import delete

from agentflorence.api.client import ApiError
from agentflorence.core.graph import STEPS
from agentflorence.storage import models
from tests.support.harness import Harness

pytestmark = pytest.mark.integration


def feed(app: Harness, run: str) -> list[dict[str, Any]]:
    return app.client.live(app.branch(run)["id"])


def statuses(items: list[dict[str, Any]]) -> dict[str, str]:
    return {i["node"]: i["status"] for i in items if i["type"] == "step"}


def test_the_graph_is_served(app: Harness) -> None:
    graph = app.client.graph()
    assert [n["id"] for n in graph["nodes"]] == list(STEPS)
    kinds = {n["id"]: n["kind"] for n in graph["nodes"]}
    assert (kinds["plan"], kinds["angle_pause"], kinds["research"]) == (
        "step",
        "pause",
        "placeholder",
    )
    assert {"source": "narration", "target": "approval_pause", "conditional": True} in graph[
        "edges"
    ]


def test_calls_carry_what_was_generated_and_which_tools_ran(app: Harness) -> None:
    run = app.deliver()
    items = feed(app, run)
    calls = [i for i in items if i["type"] == "call"]
    assert {"llm", "tool", "tts", "stt", "render"} <= {c["kind"] for c in calls}

    angles = next(c for c in calls if c["node"] == "angles")
    assert angles["status"] == "succeeded" and angles["output"]["content"]
    assert "input" not in angles  # fetched on demand, it can be large
    assert app.client.call(angles["call_id"])["input"]["messages"]

    writer = [c for c in calls if c["node"] == "scene" and c["kind"] == "llm"]
    assert any(c["output"]["tool_calls"] for c in writer)
    tool = next(c for c in calls if c["kind"] == "tool")
    assert tool["model"] == "submit_scene" and tool["input"]["input"]

    assert "continuation" not in json.dumps(items)
    assert any(i["type"] == "gate" and i["passed"] for i in items)
    assert [i["node"] for i in items if i["type"] == "decision"] == [
        "angle_pause",
        "approval_pause",
    ]
    assert [i["at"] for i in items] == sorted(i["at"] for i in items)


def test_a_waiting_branch_shows_where_it_stopped(app: Harness) -> None:
    run = app.start()
    app.drain()
    assert statuses(feed(app, run)) == {
        "ingest": "succeeded",
        "angles": "succeeded",
        "angle_pause": "waiting",
    }


def test_a_branch_recorded_before_step_rows_still_shows_its_steps(app: Harness) -> None:
    run = app.deliver()
    with app.services.sessions.begin() as session:
        session.execute(delete(models.NodeRun))
    assert statuses(feed(app, run)) == {name: "succeeded" for name in STEPS}
    assert [i["node"] for i in feed(app, run) if i["type"] == "step"] == list(STEPS)


def test_an_unknown_branch_or_call_is_not_found(app: Harness) -> None:
    for read in (lambda: app.client.live("nope"), lambda: app.client.call("nope")):
        with pytest.raises(ApiError) as missing:
            read()
        assert missing.value.status == 404


def test_the_stream_ends_itself_once_the_branch_is_over(app: Harness) -> None:
    run = app.deliver()
    body = app.http.get(f"/api/branches/{app.branch(run)['id']}/live").text
    assert "event: item" in body and body.rstrip().endswith("data: {}")
    assert "event: end" in body
