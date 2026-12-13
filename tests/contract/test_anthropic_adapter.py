from datetime import UTC, datetime
from decimal import Decimal

import pytest

from agentflorence.core.plan import Plan
from agentflorence.providers.base import Message, ToolResultPart, quote_tokens
from tests.contract.llm_cases import SCHEMA, fixture, make_case
from tests.contract.test_llm_contract import TOOL, make


@pytest.mark.parametrize("model", ["claude-opus-5-5", "claude-sonnet-5-5"])
async def test_streams_with_explicit_effort_and_structured_output(model: str) -> None:
    case = make_case("anthropic", model=model)
    result = await case.adapter.generate(
        make(case.model, output_schema=SCHEMA, params={"effort": "low", "temperature": 0.5})
    )

    (body,) = case.wire.requests
    assert body["stream"] is True
    assert body["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in case.wire.betas[0]
    assert body["output_config"]["effort"] == "low"
    fmt = body["output_config"]["format"]
    assert fmt["type"] == "json_schema"
    assert fmt["schema"]["additionalProperties"] is False
    assert "minLength" not in fmt["schema"]["properties"]["answer"]
    assert not {"temperature", "top_p", "top_k", "thinking", "cache_control"} & body.keys()
    assert result.provider_request_id == "request-case"
    (line,) = result.usage
    assert (
        line.input_tokens,
        line.cache_read_tokens,
        line.cache_write_tokens,
        line.output_tokens,
        line.reasoning_tokens,
    ) == (40, 5, 4, 7, 3)


async def test_strict_tools_replay_the_whole_fallback_content() -> None:
    case = make_case("anthropic", response="fallback")
    first = make(case.model, tools=[TOOL])
    result = await case.adapter.generate(first)
    continuation = result.continuation
    assert continuation is not None
    assert continuation.data == fixture("anthropic", "fallback")["content"]
    assert result.served_model == "claude-opus-5"
    assert result.content == "I will check. "
    assert result.tool_calls[0].input == {"files": {}}
    assert [line.model for line in result.usage] == [case.model, "claude-opus-5"]
    assert [line.reasoning_tokens for line in result.usage] == [None, 6]
    assert result.usage[-1].raw["type"] == "fallback_message"
    at = datetime.now(UTC)
    costs = [
        case.prices.cost(f"anthropic/{line.model}", line, at, {}).cost_usd for line in result.usage
    ]
    assert costs == [Decimal("0.000241"), Decimal("0.000404")]

    case.wire.response = "end"
    history = [
        *first.messages,
        Message(role="assistant", content=[continuation]),
        Message(role="user", content=[ToolResultPart(id="toolu_case", content="ok")]),
    ]
    await case.adapter.generate(make(case.model, tools=[TOOL], messages=history))
    sent, replay = case.wire.requests
    assert sent["output_config"]["effort"]
    assert sent["tool_choice"] == {"type": "auto"}
    assert sent["cache_control"] == {"type": "ephemeral"}
    assert sent["tools"][0]["strict"] is True
    assert sent["tools"][0]["input_schema"] == TOOL.input_schema
    assert replay["tools"] == sent["tools"]
    assert replay["system"] == sent["system"]
    assert replay["messages"][:1] == sent["messages"]
    assert replay["messages"][1]["content"] == continuation.data


def test_quote_reserves_for_the_attempt_and_one_fallback() -> None:
    case = make_case("anthropic")
    request = make(case.model)
    at = datetime.now(UTC)
    first = quote_tokens(case.prices, f"anthropic/{case.model}", request, 100, at).amount
    # A fallback also reads the declined attempt's partial output, hence the extra 100.
    dearest = max(
        quote_tokens(case.prices, f"anthropic/{model}", request, 100, at, input_overhead=100).amount
        for model in ("claude-opus-5", "claude-opus-4-8")
    )
    assert case.adapter.quote(request).amount == first + dearest


async def test_history_drops_the_declined_models_thinking_and_tool_calls() -> None:
    case = make_case("anthropic", response="fallback_midway")
    first = make(case.model, tools=[TOOL])
    result = await case.adapter.generate(first)
    continuation = result.continuation
    assert continuation is not None
    assert [call.id for call in result.tool_calls] == ["toolu_case"]
    # Anything left unanswered before the switch would make the next request invalid.
    kept = [block["type"] for block in continuation.data]
    assert kept == ["text", "fallback", "thinking", "tool_use"]
    assert continuation.data[-1]["id"] == "toolu_case"


async def test_refusal_is_an_outcome_with_observed_usage() -> None:
    case = make_case("anthropic", response="refusal")
    result = await case.adapter.generate(make(case.model))
    assert result.stop_reason == "refusal"
    assert result.content == "" and result.tool_calls == []
    assert result.usage[0].input_tokens == 40
    assert result.usage[0].raw["billing"] == "not_billed"


async def test_keeps_maps_that_claude_cannot_express() -> None:
    case = make_case("anthropic", response="plan")
    result = await case.adapter.generate(make(case.model, output_schema=Plan.model_json_schema()))
    sent = case.wire.requests[0]["output_config"]["format"]["schema"]

    # Claude allows no arbitrary keys: sent as it is, every colour map would come back empty.
    roles = sent["$defs"]["PlanLine"]["properties"]["colour_roles"]
    assert roles["type"] == "array"
    assert set(roles["items"]["properties"]) == {"key", "value"}
    plan = Plan.model_validate_json(result.content)
    assert plan.lines[0].colour_roles == {"primary": "the square"}
