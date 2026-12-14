"""Re-running from a step: a new branch from the checkpoint, the original left as it was."""

from typing import Any

import pytest
from sqlalchemy import select

from agentflorence.api.client import ApiError
from agentflorence.storage import models
from agentflorence.workflow import fork
from tests.support.harness import Harness

pytestmark = pytest.mark.integration


def branch_of(app: Harness, run: str, branch_id: str) -> dict[str, Any]:
    found: dict[str, Any] = next(
        b for b in app.client.inspect(run)["branches"] if b["id"] == branch_id
    )
    return found


def open_pause(app: Harness, run: str, branch_id: str, kind: str) -> dict[str, Any]:
    pauses = [p for p in branch_of(app, run, branch_id)["pauses"] if p["status"] == "open"]
    assert [p["kind"] for p in pauses] == [kind]
    pause: dict[str, Any] = pauses[0]
    return pause


def steps(app: Harness, branch_id: str) -> dict[str, str]:
    return {i["node"]: i["status"] for i in app.client.live(branch_id) if i["type"] == "step"}


def rerun(app: Harness, run: str, step: str) -> str:
    created = app.client.rerun(app.branch(run)["id"], step)
    assert created["run_id"] == run
    app.drain()
    return created["branch_id"]


def schema_titles(app: Harness) -> list[str]:
    return [(r.output_schema or {}).get("title", "writer") for r in app.llm.requests]


def test_from_the_scene_reuses_narration_and_delivers_a_second_video(app: Harness) -> None:
    run = app.deliver()
    original = app.branch(run)
    app.llm.requests.clear()
    new = rerun(app, run, "scene")

    again = branch_of(app, run, new)
    assert again["status"] == "delivered" and again["repetition"] == 2
    assert again["forked_from"] == {"branch_id": original["id"], "step": "scene"}
    assert again["narration"]["audio"] == original["narration"]["audio"]
    assert again["video"]["provenance"]["forked_from"]["step"] == "scene"
    assert not {"Angles", "Plan", "Critique"} & set(schema_titles(app))
    assert branch_of(app, run, original["id"]) == original
    seen = steps(app, new)
    assert seen["narration"] == "reused" and seen["scene"] == "succeeded"
    assert not [i for i in app.client.live(new) if i.get("kind") == "tts"]


def test_reused_steps_keep_their_place_among_the_decisions(app: Harness) -> None:
    run = app.deliver()
    new = rerun(app, run, "scene")
    order = [i["node"] for i in app.client.live(new) if i["type"] in {"step", "decision"}]
    assert order[:5] == ["ingest", "angles", "angle_pause", "angle_pause", "research"]


def test_from_plan_asks_for_approval_again(app: Harness) -> None:
    run = app.deliver()
    app.llm.requests.clear()
    new = rerun(app, run, "plan")
    assert schema_titles(app) == ["Plan", "Critique", "Plan"]
    pause = open_pause(app, run, new, "approval")
    app.client.approve(pause["id"], pause["input_hash"])
    app.drain()
    assert branch_of(app, run, new)["status"] == "delivered"


def test_from_the_angle_pause_lets_the_owner_choose_differently(app: Harness) -> None:
    run = app.deliver()
    app.llm.requests.clear()
    new = rerun(app, run, "angle_pause")
    assert not app.llm.requests
    pause = open_pause(app, run, new, "angle")
    app.client.pick(pause["id"], pause["input_hash"], text="A different idea entirely")
    app.drain()
    assert open_pause(app, run, new, "approval")["payload"]["plan"]["lines"][0]["text"] == (
        "A different idea entirely"
    )


@pytest.mark.parametrize("step", ["approval_pause", "narration", "review", "render"])
def test_from_the_later_steps(app: Harness, step: str) -> None:
    run = app.deliver()
    new = rerun(app, run, step)
    if step == "approval_pause":
        pause = open_pause(app, run, new, "approval")
        app.client.approve(pause["id"], pause["input_hash"])
        app.drain()
    assert branch_of(app, run, new)["status"] == "delivered"
    kinds = [i["kind"] for i in app.client.live(new) if i["type"] == "call"]
    assert ("tts" in kinds) == (step in {"approval_pause", "narration"})


def test_from_the_start_is_a_fresh_branch(app: Harness) -> None:
    run = app.deliver()
    new = rerun(app, run, "ingest")
    open_pause(app, run, new, "angle")


def test_a_fork_can_be_forked_from_a_step_it_reused(app: Harness) -> None:
    run = app.deliver()
    first = rerun(app, run, "render")
    second = app.client.rerun(first, "scene")["branch_id"]
    app.drain()
    assert branch_of(app, run, second)["status"] == "delivered"


def test_seeding_again_after_a_crash_copies_nothing_twice(
    app: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = app.deliver()
    real = fork.write_checkpoint

    def crash(*args: Any) -> None:
        monkeypatch.setattr(fork, "write_checkpoint", real)
        raise RuntimeError("died between the copy and the checkpoint")

    monkeypatch.setattr(fork, "write_checkpoint", crash)
    new = rerun(app, run, "scene")
    assert branch_of(app, run, new)["status"] == "failed"
    app.client.resume(new)
    app.drain()
    assert branch_of(app, run, new)["status"] == "delivered"
    with app.services.sessions() as session:
        copies = session.scalars(
            select(models.Narration).where(models.Narration.branch_id == new)
        ).all()
    assert len(copies) == 1


def test_what_cannot_be_rerun_is_refused(app: Harness) -> None:
    run = app.start()
    branch = app.branch(run)["id"]

    def refused(step: str) -> int:
        with pytest.raises(ApiError) as error:
            app.client.rerun(branch, step)
        return error.value.status

    assert refused("ingest") == 409  # still queued
    app.drain()
    assert refused("scene") == 409  # not reached
    assert refused("research") == 422  # an empty placeholder
    assert refused("nonsense") == 422
    assert len(app.client.inspect(run)["branches"]) == 1
