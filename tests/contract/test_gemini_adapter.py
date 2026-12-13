from datetime import UTC, datetime

import pytest

from agentflorence.core.errors import ProviderError
from agentflorence.core.plan import Plan
from agentflorence.providers.base import ImagePart, Message, TextPart, ToolResultPart, quote_tokens
from tests.contract.llm_cases import SCHEMA, fixture, make_case
from tests.contract.test_llm_contract import TOOL, make


def _gemini_date(monkeypatch: pytest.MonkeyPatch, at: datetime) -> None:
    from agentflorence.providers import gemini

    class FrozenTime:
        @staticmethod
        def now(tz: object = None) -> datetime:
            return at

    monkeypatch.setattr(gemini, "datetime", FrozenTime)


@pytest.mark.parametrize("model", ["gemini-3.6-flash", "gemini-3.8-flash", "gemini-4-carbon"])
async def test_sends_thinking_level_and_schema_without_temperature(
    model: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _gemini_date(monkeypatch, datetime(2026, 12, 13, tzinfo=UTC))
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


async def test_leaves_out_the_list_length_limit_that_google_rejects() -> None:
    case = make_case("gemini", model="gemini-4-carbon")
    schema = Plan.model_json_schema()
    await case.adapter.generate(make(case.model, output_schema=schema))
    sent = case.wire.requests[0]["generationConfig"]["responseJsonSchema"]

    # A 40-item limit on a list of objects is refused as "too many states for serving".
    # The reply is still checked against the full schema on our side.
    assert "maxItems" not in sent["properties"]["lines"]
    assert sent["properties"]["lines"]["minItems"] == 1
    assert sent["$defs"] == schema["$defs"]
    assert schema["properties"]["lines"]["maxItems"] == 40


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


async def test_automatic_cache_writes_are_priced_from_the_day_they_are_billed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = make_case("gemini", model="gemini-4-carbon")
    _gemini_date(monkeypatch, datetime(2027, 1, 11, tzinfo=UTC))
    (before,) = (await case.adapter.generate(make(case.model))).usage
    _gemini_date(monkeypatch, datetime(2027, 1, 12, tzinfo=UTC))
    (after,) = (await case.adapter.generate(make(case.model))).usage

    # Gemini 4 writes eligible context to its cache unasked, and does not report how much.
    assert before.input_tokens and before.cache_write_tokens == 0
    assert (after.input_tokens, after.cache_write_tokens) == (0, before.input_tokens)
    assert after.cache_read_tokens == before.cache_read_tokens


@pytest.mark.parametrize(("status", "again"), [(400, False), (429, True), (500, True), (503, True)])
async def test_an_error_reply_from_google_is_not_billed(status: int, again: bool) -> None:
    case = make_case("gemini", error_status=status)
    with pytest.raises(ProviderError) as raised:
        await case.adapter.generate(make(case.model))
    error = raised.value
    # Google does not charge for 4xx or 5xx replies, so the outcome is known and safe to retry.
    assert (error.billing, error.outcome_unknown, error.retryable) == ("not_billed", False, again)


@pytest.mark.parametrize(("period", "again"), [("day", False), ("minute", True)])
async def test_a_used_up_daily_limit_is_not_retried(period: str, again: bool) -> None:
    case = make_case(
        "gemini",
        error_status=429,
        error_message=f"Generate content requests per {period} limit exceeded on Free Tier.",
    )
    with pytest.raises(ProviderError) as raised:
        await case.adapter.generate(make(case.model))
    # Waiting cannot bring back a day's quota, and each refused request still counts against it.
    assert raised.value.retryable is again
