import json
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from agentflorence.core.errors import ProviderError
from agentflorence.providers.base import Message, ToolResultPart, input_upper_bound
from tests.contract.llm_cases import SCHEMA, fixture, make_case
from tests.contract.test_llm_contract import TOOL, make


async def test_json_object_and_cache_usage() -> None:
    case = make_case("deepseek")
    request = make(case.model, output_schema=SCHEMA, params={"effort": "high", "temperature": 0.7})
    result = await case.adapter.generate(request)
    (sent,) = case.wire.requests
    assert case.wire.paths == ["https://api.deepseek.com/chat/completions"]
    assert sent["response_format"] == {"type": "json_object"}
    instruction = sent["messages"][0]["content"]
    # JSON mode takes no schema, so it is written out, and priced with the rest of the input.
    assert "JSON" in instruction and json.dumps(SCHEMA) in instruction
    assert sent["reasoning_effort"] == "high"
    assert "temperature" not in sent
    assert not case.adapter.capabilities(case.model).structured_output
    (line,) = result.usage
    assert (
        line.input_tokens,
        line.cache_read_tokens,
        line.cache_write_tokens,
        line.output_tokens,
        line.reasoning_tokens,
    ) == (15, 5, 0, 7, 3)
    ref = f"deepseek/{case.model}"
    for day, hour, expected in [
        (15, 2, "0.000012930"),
        (15, 5, "0.000006465"),
        (14, 2, "0.000006465"),
    ]:
        assert case.prices.cost(
            ref, line, datetime(2026, 12, day, hour, tzinfo=UTC), {}
        ).cost_usd == (Decimal(expected))
    assert (
        case.adapter.quote(request).amount
        == (
            Decimal(input_upper_bound(request) + len(instruction) - len(request.system))
            * Decimal("0.3")
            + 100 * Decimal("1.2")
        )
        / 1_000_000
    )


async def test_tools_replay_reasoning_content() -> None:
    case = make_case("deepseek")
    first = make(case.model, tools=[TOOL])
    result = await case.adapter.generate(first)
    assert result.continuation
    history = [
        *first.messages,
        Message(role="assistant", content=[result.continuation]),
        Message(role="user", content=[ToolResultPart(id=result.tool_calls[0].id, content="ok")]),
    ]
    await case.adapter.generate(make(case.model, tools=[TOOL], messages=history))
    assert (
        case.wire.requests[1]["messages"][2] == fixture("deepseek", "tool")["choices"][0]["message"]
    )
    assert case.wire.requests[1]["messages"][3] == {
        "role": "tool",
        "tool_call_id": "call_case",
        "content": "ok",
    }


async def test_generation_failure_with_usage_is_billed() -> None:
    case = make_case("deepseek", response="generation_error")
    with pytest.raises(ProviderError) as raised:
        await case.adapter.generate(make(case.model))
    assert raised.value.billing == "billed"
    assert not raised.value.outcome_unknown
    ((line, ref),) = raised.value.usage
    assert line.output_tokens == 7
    assert ref == "deepseek/deepseek-flash"


@pytest.mark.parametrize(
    ("overrides", "sent_effort"),
    [
        ({"tools": [TOOL]}, "low"),
        ({"tools": [TOOL], "params": {"effort": "high"}}, "high"),
        ({}, None),
    ],
    ids=["writing_with_tools", "owner_choice", "plain_step"],
)
async def test_long_thinking_is_off_by_default_when_writing_with_tools(
    overrides: dict[str, object], sent_effort: str | None
) -> None:
    case = make_case("deepseek")
    await case.adapter.generate(make(case.model, **overrides))
    (sent,) = case.wire.requests
    # DeepSeek thinks at "high" unless told otherwise, and can spend a whole reply doing it.
    assert sent.get("reasoning_effort") == sent_effort
