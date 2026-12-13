"""Local SDK transports backed by the vendors' documented wire formats."""

import json
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx2

from agentflorence.observability.cost import PeakWindow, Price, PriceList, TokenRates
from agentflorence.providers.base import Capabilities, LLMProvider
from agentflorence.providers.registry import ModelEntry, Registry

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "providers"
MODELS = {
    "anthropic": "claude-opus-5-5",
    "gemini": "gemini-3.8-flash",
    "deepseek": "deepseek-flash",
    "openai_compat": "vendor-model",
}
SCHEMA = {
    "type": "object",
    "properties": {"answer": {"type": "string", "minLength": 2}},
    "required": ["answer"],
}


def fixture(provider: str, response: str) -> dict[str, Any]:
    fixtures: dict[str, dict[str, Any]] = json.loads((FIXTURES / f"{provider}.json").read_text())
    return fixtures[response]


@dataclass
class Wire:
    provider: str
    response: str | None = None
    error_status: int | None = None
    disconnect: bool = False
    error_message: str | None = None
    requests: list[dict[str, Any]] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)
    betas: list[str] = field(default_factory=list)

    def reply(self, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        self.requests.append(body)
        self.paths.append(str(request.url))
        self.betas.append(request.headers.get("anthropic-beta", ""))
        if self.disconnect:
            raise httpx2.ReadTimeout("Transport interrupted", request=request)
        if self.error_status:
            error = fixture(self.provider, "server_error")
            if self.error_message:
                error["error"]["message"] = self.error_message
            return httpx2.Response(self.error_status, json=error)
        messages = body.get("messages", body.get("contents"))
        has_history = any(m["role"] in ("assistant", "model") for m in messages)
        response = self.response or ("tool" if body.get("tools") and not has_history else "end")
        payload = fixture(self.provider, response)
        if self.provider == "anthropic":
            return stream_message(payload, body["model"])
        return httpx2.Response(200, json=payload, headers={"x-request-id": "request-case"})


def stream_message(payload: dict[str, Any], model: str) -> httpx2.Response:
    usage = payload["usage"]
    initial = (usage.get("iterations") or [usage])[0]
    message = {
        "id": "msg_case",
        "type": "message",
        "role": "assistant",
        "model": initial.get("model", model),
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": {
            "input_tokens": initial["input_tokens"],
            "cache_creation_input_tokens": initial["cache_creation_input_tokens"],
            "cache_read_input_tokens": initial["cache_read_input_tokens"],
            "output_tokens": 0,
        },
    }
    events: list[dict[str, Any]] = [{"type": "message_start", "message": message}]
    for index, block in enumerate(payload["content"]):
        opening = block.copy()
        deltas = []
        match block["type"]:
            case "tool_use":
                opening["input"] = {}
                deltas = [{"type": "input_json_delta", "partial_json": json.dumps(block["input"])}]
            case "thinking":
                opening.update(thinking="", signature="")
                deltas = [
                    {"type": "thinking_delta", "thinking": block["thinking"]},
                    {"type": "signature_delta", "signature": block["signature"]},
                ]
            case "text":
                opening["text"] = ""
                deltas = [{"type": "text_delta", "text": block["text"]}]
        events.append({"type": "content_block_start", "index": index, "content_block": opening})
        events.extend(
            {"type": "content_block_delta", "index": index, "delta": delta} for delta in deltas
        )
        events.append({"type": "content_block_stop", "index": index})
    events += [
        {
            "type": "message_delta",
            "delta": {
                "stop_reason": payload["stop_reason"],
                "stop_sequence": None,
                "stop_details": payload.get("stop_details"),
            },
            "usage": usage,
        },
        {"type": "message_stop"},
    ]
    sse = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
    return httpx2.Response(
        200, text=sse, headers={"content-type": "text/event-stream", "request-id": "request-case"}
    )


@dataclass
class Case:
    adapter: LLMProvider
    model: str
    prices: PriceList
    wire: Wire


def price(
    ref: str, input_rate: str, read: str, write: str, output: str, window: PeakWindow | None = None
) -> Price:
    return Price(
        ref=ref,
        currency="USD",
        effective_from=date(2020, 1, 1),
        window=window,
        per_million=TokenRates(
            input=Decimal(input_rate),
            cache_read=Decimal(read),
            cache_write=Decimal(write),
            output=Decimal(output),
        ),
    )


def make_case(
    provider: str,
    *,
    model: str | None = None,
    capabilities: Capabilities | None = None,
    response: str | None = None,
    error_status: int | None = None,
    disconnect: bool = False,
    error_message: str | None = None,
) -> Case:
    model = model or MODELS[provider]
    ref = f"{provider}/{model}"
    entry = ModelEntry(
        id=model,
        provider=provider,
        endpoint="https://compat.invalid/v1" if provider == "openai_compat" else None,
        capabilities=capabilities
        or Capabilities(
            image_input=True,
            native_tools=True,
            structured_output=provider != "deepseek",
            params=["max_output_tokens", "temperature", "effort"],
            effort_levels=["low", "medium", "high"],
        ),
        max_output_tokens=100,
        context_tokens=10000,
        price_ref=ref,
    )
    rows = [price(ref, "4", "0.2", "5", "20")]
    if provider == "anthropic":
        rows += [
            price("anthropic/claude-opus-5", "5", "0.5", "6.25", "25"),
            price("anthropic/claude-opus-4-8", "5", "0.5", "6.25", "25"),
            price("anthropic/claude-sonnet-5", "2", "0.2", "2.50", "10"),
        ]
    if provider == "deepseek":
        window = PeakWindow(
            days=["mon", "tue", "wed", "thu", "fri"],
            hours=[(1, 4), (6, 10)],
            excluded_dates=[date(2026, 12, 14)],
        )
        rows = [
            price(ref, "0.15", "0.003", "0", "0.6"),
            price(ref, "0.3", "0.006", "0", "1.2", window),
        ]
    prices = PriceList("contract", rows)
    wire = Wire(provider, response, error_status, disconnect, error_message)
    registry = Registry([entry], model, "contract")
    transport = httpx2.MockTransport(wire.reply)
    adapter: LLMProvider
    if provider == "anthropic":
        from agentflorence.providers.anthropic import AnthropicLLM

        adapter = AnthropicLLM(prices, registry, "offline-test", transport=transport)
    elif provider == "gemini":
        from agentflorence.providers.gemini import GeminiLLM

        adapter = GeminiLLM(prices, registry, "offline-test", transport=transport)
    elif provider == "deepseek":
        from agentflorence.providers.deepseek import DeepSeekLLM

        adapter = DeepSeekLLM(prices, registry, "offline-test", transport=transport)
    else:
        from agentflorence.providers.openai_compat import OpenAICompatLLM

        adapter = OpenAICompatLLM(prices, registry, "offline-test", transport=transport)
    return Case(adapter, model, prices, wire)
