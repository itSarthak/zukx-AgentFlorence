import json

import pytest
from sqlalchemy import select

from agentflorence.storage import models
from tests.support.harness import Harness

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("writer", ["fake-writer-good", "fake-writer-text-only"])
def test_native_and_json_writers_share_tools_and_keep_history(app: Harness, writer: str) -> None:
    app.services.registry.reviewer = "fake-reviewer-picky"
    run = app.deliver(models=[writer], limits={"review_rounds": 1})
    branch = app.branch(run)
    assert branch["status"] == "delivered", branch["stop_reason"]
    requests = [
        req
        for req in app.llm.requests
        if req.tools or (req.output_schema or {}).get("title") == "SceneAction"
    ]
    assert len(requests) >= 2
    assert requests[1].messages[: len(requests[0].messages)] == requests[0].messages
    with app.services.sessions() as session:
        calls = session.scalars(select(models.Call).where(models.Call.kind == "tool")).all()
    assert {call.requested_model for call in calls} >= {"submit_scene", "run_checks"}
    inputs = [json.loads(app.services.artifacts.get(call.request_hash)) for call in calls]
    assert all(
        isinstance(item["input"]["files"], list)
        for item in inputs
        if item["tool"] == "submit_scene"
    )
    if writer.endswith("text-only"):
        assert branch["assistance"]["reviewer_assisted"] is True
        assert any(
            "readout feels crowded" in part.text
            for req in requests
            for msg in req.messages
            for part in msg.content
            if part.type == "text"
        )
        assert not any(
            part.type == "image" for req in requests for msg in req.messages for part in msg.content
        )
    assert app.client.inspect(run)["provenance"]["theme_version"]


def test_model_turn_limit_prevents_more_writer_calls(app: Harness) -> None:
    run = app.deliver(models=["fake-writer-always-fail"], limits={"max_turns": 6})
    branch = app.branch(run)
    assert branch["status"] == "stopped_limit"
    assert "turn limit" in branch["stop_reason"]
    assert len(app.llm.requests) == 6


def test_bad_model_tool_input_never_reaches_the_renderer(
    app: Harness,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from agentflorence.providers.base import GenerationRequest, ToolCall

    fake = app.llm._answer

    def answer(request: GenerationRequest) -> tuple[str, list[ToolCall]]:
        if request.tools and len(request.messages) == 1:
            return "", [
                ToolCall(
                    id="invalid",
                    name="submit_scene",
                    input={"files": [{"name": "../Scene.jsx", "source": "untrusted"}], "cues": []},
                )
            ]
        if request.tools and len(request.messages) == 3:
            return fake(request.model_copy(update={"messages": request.messages[:1]}))
        return fake(request)

    monkeypatch.setattr(app.llm, "_answer", answer)
    run = app.deliver()
    assert app.branch(run)["status"] == "delivered"
    with app.services.sessions() as session:
        calls = session.scalars(select(models.Call).where(models.Call.kind == "tool")).all()
    assert any(
        json.loads(app.services.artifacts.get(call.response_hash or ""))["is_error"]
        for call in calls
        if call.requested_model == "submit_scene"
    )
    assert not any("../Scene.jsx" in job["scene"] for job in app.renderer.jobs)
