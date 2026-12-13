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

ROOT = Path(__file__).resolve().parents[2]


def fake() -> tuple[LLMProvider, str]:
    return FakeLLM(PriceList.load(ROOT / "config" / "prices.yaml")), "fake-writer-good"


ADAPTERS: list[Callable[[], tuple[LLMProvider, str]]] = [fake]
TOOL = ToolSpec(
    name="submit_scene",
    description="Submit scene files",
    input_schema={"type": "object", "properties": {"files": {"type": "object"}}},
)


@pytest.fixture(params=ADAPTERS, ids=lambda f: f.__name__)
def adapter(request: pytest.FixtureRequest) -> tuple[LLMProvider, str]:
    made: tuple[LLMProvider, str] = request.param()
    return made


def make(model: str, **kw: object) -> GenerationRequest:
    base: dict[str, object] = {
        "model": model,
        "system": "s",
        "messages": [Message(role="user", content=[TextPart(text="hello")])],
        "correlation_id": "c",
        "call_key": "k",
    }
    return GenerationRequest.model_validate({**base, **kw})


def test_capabilities(adapter: tuple[LLMProvider, str]) -> None:
    provider, model = adapter
    capabilities = provider.capabilities(model)
    assert isinstance(capabilities.image_input, bool)
    assert "max_output_tokens" in capabilities.params


def test_quote_is_a_finite_upper_bound(adapter: tuple[LLMProvider, str]) -> None:
    provider, model = adapter
    request = make(model)
    quote = provider.quote(request)
    result = asyncio.run(provider.generate(request))
    prices = PriceList.load(ROOT / "config" / "prices.yaml")
    cost = sum(
        (
            prices.cost("fake/llm", line, datetime.now(UTC), fx={}).cost_usd or Decimal(0)
            for line in result.usage
        ),
        Decimal(0),
    )
    assert quote.currency == "USD"
    assert Decimal(0) < cost <= quote.amount


def test_generate_reports_usage_stop_reason_and_model(
    adapter: tuple[LLMProvider, str],
) -> None:
    provider, model = adapter
    result = asyncio.run(provider.generate(make(model)))
    assert result.stop_reason == "end"
    assert result.content and result.served_model and result.provider_request_id
    assert result.usage and all(total_tokens(line) is not None for line in result.usage)


def test_tool_use_and_continuation_round_trip(adapter: tuple[LLMProvider, str]) -> None:
    provider, model = adapter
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
