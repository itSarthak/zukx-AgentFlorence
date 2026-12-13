"""Claude's Messages stream carries the assistant history and per-attempt usage."""

import json
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, cast

import httpx2
from anthropic import APIError, APIStatusError, AsyncAnthropic, omit, transform_schema
from anthropic.types.beta import BetaMessageParam, BetaOutputConfigParam, BetaToolParam, BetaUsage

from agentflorence.core.errors import ProviderError, vendor_reason
from agentflorence.core.money import Money
from agentflorence.core.usage import UsageLine
from agentflorence.observability.cost import PriceList
from agentflorence.providers._common import (
    DEFAULT_TIMEOUT_S,
    http_client,
    output_limit,
    replay,
    request_error,
    require_key,
)
from agentflorence.providers.base import (
    Capabilities,
    Continuation,
    GenerationRequest,
    GenerationResult,
    StopReason,
    ToolCall,
    quote_tokens,
)
from agentflorence.providers.registry import CLAUDE_FALLBACKS, Registry

_ADAPTER = "anthropic"
_STOP: dict[str, StopReason] = {
    "end_turn": "end",
    "tool_use": "tool_use",
    "max_tokens": "max_tokens",
    "refusal": "refusal",
}
_UNBILLED_EARLY_REFUSALS = {None, "cyber", "general_harms", "cryptanalysis"}


def _messages(request: GenerationRequest, images: bool) -> list[BetaMessageParam]:
    messages: list[BetaMessageParam] = []
    for message in request.messages:
        content: list[dict[str, Any]] = []
        for part in message.content:
            if part.type == "text":
                content.append({"type": "text", "text": part.text})
            elif part.type == "image" and images:
                content.append(
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": part.media_type,
                            "data": part.data,
                        },
                    }
                )
            elif part.type == "tool_result":
                content.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": part.id,
                        "content": part.content,
                        "is_error": part.is_error,
                    }
                )
            elif part.type == "continuation":
                replay(part, _ADAPTER)
                content.extend(part.data)
        if content:
            # Replaying API content includes opaque fields beyond the typed tool and text shapes.
            messages.append(cast(BetaMessageParam, {"role": message.role, "content": content}))
    return messages


def _replayable(content: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The history to send back. After a switch, the declined model's thinking and calls go."""
    switch = max((i for i, b in enumerate(content) if b["type"] == "fallback"), default=0)
    dropped = {"thinking", "redacted_thinking", "connector_text", "tool_use"}
    return [b for i, b in enumerate(content) if i >= switch or b["type"] not in dropped]


def _is_map(node: Any) -> bool:
    return (
        isinstance(node, dict)
        and node.get("type") == "object"
        and isinstance(node.get("additionalProperties"), dict)
        and "properties" not in node
    )


def _closed(node: Any) -> Any:
    """Claude allows no arbitrary keys, so a map is asked for as a list of entries."""
    if isinstance(node, list):
        return [_closed(value) for value in node]
    if not isinstance(node, dict):
        return node
    if not _is_map(node):
        return {key: _closed(value) for key, value in node.items()}
    entry = {
        "type": "object",
        "properties": {"key": {"type": "string"}, "value": _closed(node["additionalProperties"])},
        "required": ["key", "value"],
        "additionalProperties": False,
    }
    return {"type": "array", "description": "A map, written as one entry per key.", "items": entry}


def _reopen(value: Any, schema: dict[str, Any], defs: dict[str, Any]) -> Any:
    """Turn those lists back into the maps the caller's schema describes."""
    if "$ref" in schema:
        schema = defs[schema["$ref"].rsplit("/", 1)[-1]]
    if isinstance(value, list):
        if _is_map(schema):
            inner = schema["additionalProperties"]
            return {item["key"]: _reopen(item["value"], inner, defs) for item in value}
        return [_reopen(item, schema.get("items", {}), defs) for item in value]
    if isinstance(value, dict):
        known = schema.get("properties", {})
        return {key: _reopen(item, known.get(key, {}), defs) for key, item in value.items()}
    return value


def _restored(content: str, schema: dict[str, Any]) -> str:
    if _closed(schema) == schema:
        return content
    try:
        value = json.loads(content)
        return json.dumps(_reopen(value, schema, schema.get("$defs", {})), ensure_ascii=False)
    except (ValueError, KeyError, TypeError):
        # A cut-off reply is left as it is, for the caller's own validation to reject.
        return content


def _usage(
    usage: BetaUsage, served_model: str, refusals: Mapping[str, str | None]
) -> list[UsageLine]:
    attempts = [
        attempt
        for attempt in usage.iterations or ()
        if attempt.type in ("message", "fallback_message")
    ]
    lines = []
    for index, item in enumerate(attempts or [usage]):
        raw = item.model_dump(mode="json", exclude_unset=True)
        model = raw.get("model") or served_model
        if (
            item.output_tokens == 0
            and model in refusals
            and refusals[model] in _UNBILLED_EARLY_REFUSALS
        ):
            # Claude reports tokens even for these unbilled attempts. Keep both facts.
            raw["billing"] = "not_billed"
        details = raw.get("output_tokens_details")
        if details is None and index == len(attempts) - 1 and usage.output_tokens_details:
            # Top-level output details describe only the final attempt.
            details = usage.output_tokens_details.model_dump()
        lines.append(
            UsageLine(
                model=model,
                input_tokens=item.input_tokens,
                cache_read_tokens=item.cache_read_input_tokens,
                cache_write_tokens=item.cache_creation_input_tokens,
                output_tokens=item.output_tokens,
                reasoning_tokens=details.get("thinking_tokens") if details else None,
                raw=raw,
            )
        )
    return lines


class AnthropicLLM:
    def __init__(
        self,
        prices: PriceList,
        registry: Registry,
        api_key: str,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        require_key(api_key)
        self._key = api_key
        self._prices = prices
        self._registry = registry
        self._client = AsyncAnthropic(
            api_key=api_key,
            base_url="https://api.anthropic.com",
            max_retries=0,
            open_telemetry=False,
            http_client=http_client(transport),
        )

    def capabilities(self, model: str) -> Capabilities:
        caps = self._registry.entry(model).capabilities
        return caps.model_copy(update={"params": [p for p in caps.params if p != "temperature"]})

    def quote(self, request: GenerationRequest) -> Money:
        entry = self._registry.entry(request.model)
        at = datetime.now(UTC)
        limit = output_limit(entry, request)
        # Claude also bills an injected tool prompt of up to 354 tokens for these models.
        tool_overhead = 354 if request.tools and entry.capabilities.native_tools else 0
        first = quote_tokens(
            self._prices, entry.price_ref, request, limit, at, input_overhead=tool_overhead
        )
        # A refused attempt can be billed, and one recommended model then runs again, reading
        # the first attempt's partial output as input.
        again = [
            quote_tokens(
                self._prices,
                f"anthropic/{model}",
                request,
                limit,
                at,
                input_overhead=tool_overhead + limit,
            )
            for model in CLAUDE_FALLBACKS.get(entry.vendor_model, ())
        ]
        return first + max(again, key=lambda m: m.amount) if again else first

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        entry = self._registry.entry(request.model)
        model = entry.vendor_model
        caps = self.capabilities(request.model)
        messages = _messages(request, caps.image_input)
        effort = request.params.effort if request.params.effort in caps.effort_levels else None
        output: BetaOutputConfigParam = {
            "effort": effort or ("medium" if model == "claude-opus-5-5" else "high")
        }
        if request.output_schema is not None and caps.structured_output:
            output["format"] = {
                "type": "json_schema",
                "schema": transform_schema(_closed(request.output_schema)),
            }
        tools: list[BetaToolParam] = [
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.input_schema,
                "strict": True,
            }
            for tool in request.tools
            if caps.native_tools
        ]
        started = time.monotonic()
        try:
            async with self._client.beta.messages.stream(
                model=model,
                system=request.system,
                messages=messages,
                max_tokens=output_limit(entry, request),
                output_config=output,
                tools=tools or omit,
                tool_choice={"type": "auto"} if tools else omit,
                cache_control={"type": "ephemeral"} if tools else omit,
                fallbacks="default" if model in CLAUDE_FALLBACKS else omit,
                betas=["server-side-fallback-2026-07-01"] if model in CLAUDE_FALLBACKS else omit,
                timeout=request.deadline if request.deadline is not None else DEFAULT_TIMEOUT_S,
            ) as stream:
                completed = False
                async for event in stream:
                    if event.type == "message_stop":
                        completed = True
                if not completed:
                    raise request_error(_ADAPTER)
                response = await stream.get_final_message()
                request_id = stream.request_id
        except APIStatusError as error:
            reason = vendor_reason(error.body, self._key)
            raise request_error(_ADAPTER, error.status_code, reason) from None
        except (APIError, httpx2.RequestError, ValueError):
            raise request_error(_ADAPTER) from None

        stop = _STOP.get(response.stop_reason or "", "other")
        refusals = {
            block.from_.model: block.trigger.category
            for block in response.content
            if block.type == "fallback"
        }
        if stop == "refusal" and response.stop_details is not None:
            refusals[response.model] = response.stop_details.category
        usage = _usage(response.usage, response.model, refusals)
        text: list[str] = []
        calls: list[ToolCall] = []
        if stop != "refusal":
            for block in response.content:
                if block.type == "fallback":
                    # The new model continues the text. Only its tool calls are actionable.
                    calls.clear()
                elif block.type == "text":
                    text.append(block.text)
                elif block.type == "tool_use" and stop == "tool_use":
                    if not isinstance(block.input, dict):
                        raise ProviderError(
                            "anthropic returned invalid tool arguments",
                            billing="billed",
                            usage=[(line, f"anthropic/{line.model}") for line in usage],
                        )
                    calls.append(ToolCall(id=block.id, name=block.name, input=block.input))
        content = "".join(text)
        if request.output_schema is not None and caps.structured_output:
            content = _restored(content, request.output_schema)
        return GenerationResult(
            content=content,
            tool_calls=calls,
            stop_reason=stop,
            usage=usage,
            provider_request_id=request_id or response.id,
            latency_ms=int((time.monotonic() - started) * 1000),
            served_model=response.model,
            continuation=Continuation(
                adapter=_ADAPTER,
                data=_replayable([block.to_dict(mode="json") for block in response.content]),
            ),
        )
