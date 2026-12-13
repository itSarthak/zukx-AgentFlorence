"""The priced stand-in hits the cost limit through the same API as both clients."""

import pytest

from tests.support.harness import Harness

pytestmark = [pytest.mark.integration, pytest.mark.e2e]


def test_the_next_paid_call_is_stopped_before_dispatch(app: Harness) -> None:
    run_id = app.start(limits={"max_cost_usd": "0.000001"})
    app.drain()
    branch = app.web.inspect(run_id)["branches"][0]
    assert branch["status"] == "stopped_limit"
    assert "cost limit" in branch["stop_reason"]
    assert branch["totals"]["calls"] == 0
    assert not app.llm.requests
