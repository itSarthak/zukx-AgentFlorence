"""The real gates against the fake writers: a bad scene is caught, returned, fixed and delivered."""

import pytest

from tests.support.harness import Harness

pytestmark = [pytest.mark.integration, pytest.mark.e2e]


@pytest.mark.parametrize(
    ("model", "gate", "with_frame"),
    [("fake-writer-overflow", "layout", True), ("fake-writer-bad-import", "imports", False)],
)
def test_a_bad_scene_is_blocked_then_fixed(
    real: Harness, model: str, gate: str, with_frame: bool
) -> None:
    run = real.deliver(models=[model])
    branch = real.branch(run)
    assert branch["status"] == "delivered", branch["stop_reason"]
    verdicts = [g for g in branch["gates"] if g["gate"] == gate]
    assert [g["passed"] for g in verdicts][:2] == [False, True]
    assert verdicts[0]["problems"]
    if with_frame:
        assert real.client.artifact(verdicts[0]["frame"]).startswith(b"\x89PNG")
    assert [g["passed"] for g in branch["gates"] if g["gate"] == "video"] == [True]


def test_a_scene_that_never_passes_delivers_nothing(real: Harness) -> None:
    run = real.deliver(models=["fake-writer-always-fail"])
    branch = real.branch(run)
    assert branch["status"] == "failed" and branch["video"] is None
    assert "layout" in branch["stop_reason"]
