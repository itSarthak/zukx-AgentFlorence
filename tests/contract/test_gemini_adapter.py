from datetime import UTC, datetime

import pytest

from agentflorence.providers.base import ImagePart, Message, TextPart, ToolResultPart, quote_tokens
from tests.contract.llm_cases import SCHEMA, fixture, make_case
from tests.contract.test_llm_contract import TOOL, make


@pytest.mark.parametrize("model", ["gemini-3.6-flash", "gemini-3.8-flash", "gemini-4-carbon"])
async def test_sends_thinking_level_and_schema_without_temperature(model: str) -> None:
    case = make_case("gemini", model=model)
    result = await case.adapter.generate(
        make(case.model, params={"effort": "low", "temperature": 0.2}, output_schema=SCHEMA)
    )
    assert "temperature" not in case.adapter.capabilities(case.model).params
    config = case.wire.requests[0]["generationConfig"]
    assert "temperature" not in config
    # The pinned SDK preserves proto field names in these nested messages.
    assert config["thinkingConfig"] == {"thinking_level": "LOW"}
    assert config["responseMimeType"] == "application/json"
    assert config["responseJsonSchema"] == SCHEMA
    (line,) = result.usage
    assert (
        line.input_tokens,
        line.cache_read_tokens,
        line.cache_write_tokens,
        line.output_tokens,
        line.reasoning_tokens,
    ) == (15, 5, 0, 10, 3)


async def test_replays_signed_parts_and_names_the_function_response() -> None:
    case = make_case("gemini")
    opening = Message(role="user", content=[TextPart(text="hello"), ImagePart(data="AQID")])
    first = await case.adapter.generate(make(case.model, tools=[TOOL], messages=[opening]))
    assert first.content == ""
    assert first.continuation is not None
    (call,) = first.tool_calls
    history = [
        opening,
        Message(role="assistant", content=[first.continuation]),
        Message(role="user", content=[ToolResultPart(id=call.id, content="ok")]),
    ]
    await case.adapter.generate(make(case.model, tools=[TOOL], messages=history))
    sent, replay = case.wire.requests
    assert sent["contents"][0]["parts"][1]["inlineData"] == {
        "data": "AQID",
        "mime_type": "image/png",
    }
    assert replay["contents"][1] == fixture("gemini", "tool")["candidates"][0]["content"]
    response = replay["contents"][2]["parts"][0]["functionResponse"]
    assert response["name"] == "submit_scene"
    assert response["response"] == {"output": "ok"}
    assert "id" not in response


@pytest.mark.parametrize("response, stop", [("refusal", "refusal"), ("continuation", "max_tokens")])
async def test_does_not_auto_continue_and_maps_blocked_prompt(response: str, stop: str) -> None:
    case = make_case("gemini", response=response)
    result = await case.adapter.generate(make(case.model))
    assert result.stop_reason == stop
    assert len(case.wire.requests) == 1


def test_quote_reserves_thought_tokens_separately_from_candidate_limit() -> None:
    case = make_case("gemini")
    request = make(case.model, params={"max_output_tokens": 5})
    expected = quote_tokens(case.prices, f"gemini/{case.model}", request, 105, datetime.now(UTC))
    assert case.adapter.quote(request) == expected
