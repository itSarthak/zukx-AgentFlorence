from datetime import UTC, datetime

import httpx2
import pytest

from agentflorence.core.errors import InvalidInputError, PriceMissingError
from agentflorence.core.usage import total_tokens
from agentflorence.observability.cost import PriceList
from agentflorence.providers.base import Capabilities, ImagePart, Message, TextPart, quote_tokens
from agentflorence.providers.registry import ModelEntry, Registry
from tests.contract.llm_cases import SCHEMA, fixture, make_case
from tests.contract.test_llm_contract import TOOL, make


async def test_uses_registry_endpoint_and_only_declared_capabilities() -> None:
    capabilities = Capabilities(image_input=False, native_tools=False, structured_output=False)
    case = make_case("openai_compat", capabilities=capabilities, response="no_usage")
    opening = Message(role="user", content=[TextPart(text="hello"), ImagePart(data="AQID")])
    result = await case.adapter.generate(
        make(
            case.model,
            tools=[TOOL],
            messages=[opening],
            output_schema=SCHEMA,
            params={"effort": "high", "temperature": 0.4, "max_output_tokens": 900},
        )
    )
    assert case.adapter.capabilities(case.model) == capabilities
    assert case.wire.paths == ["https://compat.invalid/v1/chat/completions"]
    (sent,) = case.wire.requests
    assert not {"tools", "tool_choice", "response_format", "temperature", "reasoning_effort"} & (
        sent.keys()
    )
    assert sent["max_tokens"] == 100
    assert sent["messages"][1] == {"role": "user", "content": "hello"}
    assert result.provider_request_id == "request-case"
    (line,) = result.usage
    assert total_tokens(line) is None
    assert all(
        getattr(line, field) is None
        for field in (
            "input_tokens",
            "cache_read_tokens",
            "cache_write_tokens",
            "output_tokens",
            "reasoning_tokens",
        )
    )


async def test_sends_declared_vision_and_schema() -> None:
    case = make_case("openai_compat")
    opening = Message(role="user", content=[TextPart(text="hello"), ImagePart(data="AQID")])
    await case.adapter.generate(
        make(case.model, messages=[opening], output_schema=SCHEMA, params={"temperature": 0.4})
    )
    (sent,) = case.wire.requests
    assert sent["temperature"] == 0.4
    assert sent["response_format"]["type"] == "json_schema"
    assert sent["response_format"]["json_schema"]["schema"] == SCHEMA
    assert sent["messages"][1]["content"][1]["image_url"]["url"] == "data:image/png;base64,AQID"


async def test_missing_cache_breakdown_is_unknown() -> None:
    case = make_case("openai_compat", response="tool")
    result = await case.adapter.generate(make(case.model, tools=[TOOL]))
    (line,) = result.usage
    assert line.raw["prompt_tokens"] == 20
    assert line.input_tokens is None and line.cache_read_tokens is None
    assert line.output_tokens == 7


async def test_quote_ignores_an_output_limit_the_endpoint_cannot_enforce() -> None:
    case = make_case(
        "openai_compat",
        capabilities=Capabilities(
            image_input=False, native_tools=False, structured_output=False, params=[]
        ),
    )
    request = make(case.model, params={"max_output_tokens": 1})
    await case.adapter.generate(request)
    assert "max_tokens" not in case.wire.requests[0]
    expected = quote_tokens(
        case.prices, f"openai_compat/{case.model}", request, 100, datetime.now(UTC)
    )
    assert case.adapter.quote(request) == expected


def test_refuses_a_quote_without_token_rates() -> None:
    case = make_case("openai_compat")
    case.prices.prices[0].per_million = None
    with pytest.raises(PriceMissingError):
        case.adapter.quote(make(case.model))


async def test_compatible_endpoint_keys_are_explicitly_bound() -> None:
    from agentflorence.providers.openai_compat import OpenAICompatLLM

    caps = Capabilities(image_input=False, native_tools=False, structured_output=False)
    entries = [
        ModelEntry(
            id=model,
            provider="openai_compat",
            endpoint=f"https://{model}.invalid/v1",
            capabilities=caps,
            max_output_tokens=100,
            context_tokens=1000,
            price_ref=f"test/{model}",
        )
        for model in ("first", "second")
    ]
    registry = Registry(entries, "first", "test")
    bound_keys = {"first": "offline-first", "second": "offline-second"}
    checked = []

    def reply(request: httpx2.Request) -> httpx2.Response:
        model = request.url.host.split(".")[0]
        checked.append((model, request.headers["Authorization"] == f"Bearer {bound_keys[model]}"))
        return httpx2.Response(200, json=fixture("openai_compat", "no_usage"))

    transport = httpx2.MockTransport(reply)
    prices = PriceList("test", [])
    with pytest.raises(InvalidInputError):
        OpenAICompatLLM(prices, registry, bound_keys["first"], transport=transport)
    adapter = OpenAICompatLLM(prices, registry, bound_keys, transport=transport)
    await adapter.generate(make("first"))
    await adapter.generate(make("second"))
    assert checked == [("first", True), ("second", True)]
