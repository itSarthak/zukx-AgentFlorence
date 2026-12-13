"""Every LLM adapter, fake or real, passes this suite (Constitution I)."""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from agentflorence.core.errors import ProviderError
from agentflorence.core.usage import total_tokens
from agentflorence.observability.cost import PriceList
from agentflorence.providers.base import (
    GenerationRequest,
    LLMProvider,
    Message,
    TextPart,
    ToolResultPart,
    ToolSpec,
)
from agentflorence.providers.fake import FakeLLM
from tests.contract.llm_cases import MODELS, make_case

ROOT = Path(__file__).resolve().parents[2]


Adapter = tuple[LLMProvider, str, PriceList, Callable[[str], str]]
TOOL = ToolSpec(
    name="submit_scene",
    description="Submit scene files",
    input_schema={
        "type": "object",
        "properties": {
            "files": {"type": "object", "properties": {}, "additionalProperties": False}
        },
        "required": ["files"],
        "additionalProperties": False,
    },
)


@pytest.fixture(params=["fake", *MODELS])
def adapter(request: pytest.FixtureRequest) -> Adapter:
    name = str(request.param)
    if name == "fake":
        prices = PriceList.load(ROOT / "config" / "prices.yaml")
        return FakeLLM(prices), "fake-writer-good", prices, lambda _: "fake/llm"
    case = make_case(name)
    return case.adapter, case.model, case.prices, lambda model: f"{name}/{model}"


def make(model: str, **kw: object) -> GenerationRequest:
    base: dict[str, object] = {
        "model": model,
        "system": "s",
        "messages": [Message(role="user", content=[TextPart(text="hello")])],
        "correlation_id": "c",
        "call_key": "k",
    }
    return GenerationRequest.model_validate({**base, **kw})


def test_capabilities(adapter: Adapter) -> None:
    provider, model, *_ = adapter
    capabilities = provider.capabilities(model)
    assert isinstance(capabilities.image_input, bool)
    assert "max_output_tokens" in capabilities.params


def test_quote_is_a_finite_upper_bound(adapter: Adapter) -> None:
    provider, model, prices, price_ref = adapter
    request = make(model)
    quote = provider.quote(request)
    result = asyncio.run(provider.generate(request))
    costs = [
        prices.cost(price_ref(line.model), line, datetime.now(UTC), fx={}).cost_usd
        for line in result.usage
    ]
    assert all(cost is not None for cost in costs)
    cost = sum((cost for cost in costs if cost is not None), Decimal(0))
    assert quote.currency == "USD"
    assert Decimal(0) < cost <= quote.amount


def test_generate_reports_usage_stop_reason_and_model(
    adapter: Adapter,
) -> None:
    provider, model, *_ = adapter
    result = asyncio.run(provider.generate(make(model)))
    assert result.stop_reason == "end"
    assert result.content and result.served_model and result.provider_request_id
    assert result.usage and all(total_tokens(line) is not None for line in result.usage)


def test_tool_use_and_continuation_round_trip(adapter: Adapter) -> None:
    provider, model, *_ = adapter
    request = make(model, tools=[TOOL])
    first = asyncio.run(provider.generate(request))
    assert first.stop_reason == "tool_use" and first.tool_calls
    assert first.continuation is not None
    reply = Message(
        role="user",
        content=[ToolResultPart(id=call.id, content="ok") for call in first.tool_calls],
    )
    history = [
        *request.messages,
        Message(role="assistant", content=[first.continuation]),
        reply,
    ]
    second = asyncio.run(provider.generate(make(model, tools=[TOOL], messages=history)))
    assert second.stop_reason in ("end", "tool_use")


def test_provider_error_states_billing() -> None:
    for billing in ("not_billed", "billed", "unknown"):
        assert ProviderError("x", billing=billing).billing == billing


@pytest.mark.parametrize("name", MODELS)
@pytest.mark.parametrize("disconnect", [False, True], ids=["server_error", "timeout"])
async def test_one_dispatch_and_conservative_error(name: str, disconnect: bool) -> None:
    case = make_case(name, error_status=529 if name == "anthropic" else 503, disconnect=disconnect)
    with pytest.raises(ProviderError) as raised:
        await case.adapter.generate(make(case.model))
    assert len(case.wire.requests) == 1
    # Google says it does not bill an error reply. A lost connection tells us nothing.
    free = name == "gemini" and not disconnect
    assert raised.value.billing == ("not_billed" if free else "unknown")
    assert raised.value.outcome_unknown is not free
    assert raised.value.retryable
    assert raised.value.__suppress_context__


@pytest.mark.parametrize("name", ["anthropic", "gemini", "deepseek", "openai_compat"])
async def test_a_rejected_request_says_why_without_leaking_the_key(name: str) -> None:
    case = make_case(
        name,
        error_status=400,
        error_message="The schema is too complex. Key offline-test at https://x.invalid/?key=abc",
    )
    with pytest.raises(ProviderError) as raised:
        await case.adapter.generate(make(case.model))
    message = str(raised.value)
    assert "HTTP 400: The schema is too complex. Key [key] at [link]" in message
    assert "offline-test" not in message and "x.invalid" not in message
