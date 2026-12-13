import pytest

from agentflorence.api.client import ApiError
from tests.support.harness import Harness

pytestmark = pytest.mark.integration


def test_stale_hash_is_refused(app: Harness) -> None:
    run = app.start()
    app.drain()
    pause = app.open_pause(run)
    with pytest.raises(ApiError) as error:
        app.client.pick(pause["id"], "0" * 64, index=0)
    assert error.value.status == 409
    assert app.open_pause(run)["id"] == pause["id"]


def test_repeat_returns_the_first_result_and_a_different_one_conflicts(app: Harness) -> None:
    run = app.start()
    app.drain()
    pause = app.open_pause(run)
    first = app.client.pick(pause["id"], pause["input_hash"], index=0)
    assert app.web.pick(pause["id"], pause["input_hash"], index=0) == first
    with pytest.raises(ApiError) as error:
        app.client.pick(pause["id"], pause["input_hash"], index=1)
    assert error.value.status == 409
    app.drain()
    assert app.client.pick(pause["id"], pause["input_hash"], index=0) == first


def test_an_invalid_choice_leaves_the_pause_open(app: Harness) -> None:
    run = app.start()
    app.drain()
    pause = app.open_pause(run)
    for choice in ({"index": 7}, {"text": ""}, {}):
        with pytest.raises(ApiError):
            app.client.pick(pause["id"], pause["input_hash"], **choice)
    assert app.open_pause(run)["id"] == pause["id"]


def test_resuming_does_not_call_the_model_again(app: Harness) -> None:
    run = app.start()
    app.drain()
    assert len(app.llm.requests) == 1
    app.pick(run)
    titles = [(r.output_schema or {}).get("title") for r in app.llm.requests]
    assert titles.count("Angles") == 1
    app.approve(run)
    assert [(r.output_schema or {}).get("title") for r in app.llm.requests].count("Plan") == 2
