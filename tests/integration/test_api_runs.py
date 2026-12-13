import hashlib
from decimal import Decimal

import pytest

from agentflorence.api.client import ApiError
from tests.support.harness import Harness

pytestmark = pytest.mark.integration


def test_start_inspect_decide_and_rate(app: Harness) -> None:
    schema = app.client.config_schema()
    assert "models" in schema["schema"]["properties"]
    assert [t["name"] for t in app.client.themes()] == ["manim-style-ui"]
    assert "fake-writer-good" in [m["id"] for m in app.client.models()]

    run = app.start(title="Cores")
    branch = app.branch(run)
    with pytest.raises(ApiError) as early:
        app.client.rate(branch["id"], 4)
    assert early.value.status == 409
    app.drain()
    app.pick(run)
    app.approve(run)

    detail = app.client.inspect(run)
    branch = app.branch(run)
    assert detail["title"] == "Cores" and branch["status"] == "delivered"
    for bad in (0, 6):
        with pytest.raises(ApiError):
            app.client.rate(branch["id"], bad)
    app.client.rate(branch["id"], 5, "clear")
    assert (app.branch(run)["rating"], app.branch(run)["rating_note"]) == (5, "clear")
    row = app.client.runs()[0]
    assert [v["rating"] for v in row["videos"]] == [5] and row["status"] == "delivered"


def test_per_step_and_total_metrics(app: Harness) -> None:
    run = app.deliver()
    branch = app.branch(run)
    steps = {s["step"]: s for s in branch["steps"]}
    assert {"angles", "plan", "critique", "narration", "render"} <= set(steps)
    for step in steps.values():
        assert step["latency_ms"] >= 0 and step["status"] == "succeeded"
    assert Decimal(steps["angles"]["cost_usd"]["value"]) > 0
    assert steps["angles"]["total_tokens"]["value"] > 0
    total = sum(Decimal(s["cost_usd"]["value"]) for s in steps.values())
    assert Decimal(branch["totals"]["cost_usd"]["value"]) == total
    assert branch["totals"]["cost_usd"]["incomplete"] is False


def test_artifacts_download_with_nosniff(app: Harness) -> None:
    run = app.deliver()
    video = app.branch(run)["video"]["hash"]
    response = app.http.get(f"/api/artifacts/{video}")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-type"] == "video/mp4"
    assert hashlib.sha256(response.content).hexdigest() == video
    assert app.client.artifact(video) == response.content
    assert app.http.get(f"/api/artifacts/{'0' * 64}").status_code == 404


def test_events_resume_after_the_last_seen_id(app: Harness) -> None:
    run = app.start()
    app.drain()
    everything = app.client.events(run)
    statuses = [e["status"] for e in everything]
    assert statuses == ["queued", "running", "waiting"]
    later = app.client.events(run, after=everything[0]["id"])
    assert [e["id"] for e in later] == [e["id"] for e in everything[1:]]
    assert app.client.wait_for(run, "waiting", timeout=2)["branches"][0]["status"] == "waiting"
