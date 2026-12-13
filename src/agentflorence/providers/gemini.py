"""Gemini GenerateContent with manual, signed function-call history."""

import base64
import re
import time
from datetime import UTC, date, datetime
from typing import Any

import httpx2
from google import genai
from google.genai import errors, types

from agentflorence.core.errors import InvalidInputError, vendor_reason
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
from agentflorence.providers.registry import Registry

_ADAPTER = "gemini"
_PAID_CACHE_WRITES_START = date(2027, 1, 12)
_STOP: dict[str, StopReason] = {
    "STOP": "end",
    "MAX_TOKENS": "max_tokens",
    "CONTINUATION": "max_tokens",
    "SAFETY": "refusal",
    "RECITATION": "refusal",
    "BLOCKLIST": "refusal",
    "PROHIBITED_CONTENT": "refusal",
    "SPII": "refusal",
    "IMAGE_SAFETY": "refusal",
    "IMAGE_PROHIBITED_CONTENT": "refusal",
}
_GENERATION = re.compile(r"(?:^|/)gemini-(\d+)(?:\.(\d+))?(?:-|$)")


def _tool_id(call: types.FunctionCall, turn: int, index: int) -> str:
    return call.id or f"gemini-{turn}-{index}"


def _schema(node: Any) -> Any:
    """Without list length limits, which Google can refuse as too costly to enforce.

    Replies are validated against the full schema afterwards, so nothing is let through.
    """
    if isinstance(node, dict):
        return {key: _schema(value) for key, value in node.items() if key != "maxItems"}
    return [_schema(value) for value in node] if isinstance(node, list) else node


def _contents(request: GenerationRequest, caps: Capabilities) -> list[types.Content]:
    contents = []
    names: dict[str, tuple[str, str | None]] = {}
    for turn, message in enumerate(request.messages):
        parts = []
        for part in message.content:
            if part.type == "text":
                parts.append(types.Part(text=part.text))
            elif part.type == "image" and caps.image_input:
                parts.append(
                    types.Part.from_bytes(
                        data=base64.b64decode(part.data), mime_type=part.media_type
                    )
                )
            elif part.type == "continuation":
                replay(part, _ADAPTER)
                prior = types.Content.model_validate(part.data)
                for index, block in enumerate(prior.parts or []):
                    call = block.function_call
                    if call is not None and call.name:
                        names[_tool_id(call, turn, index)] = (call.name, call.id)
                    parts.append(block)
            elif part.type == "tool_result" and caps.native_tools:
                if part.id not in names:
                    raise InvalidInputError("unmatched Gemini tool result")
                name, call_id = names[part.id]
                response = {"error" if part.is_error else "output": part.content}
                parts.append(
                    types.Part(
                        function_response=types.FunctionResponse(
                            name=name, id=call_id, response=response
                        )
                    )
                )
        if parts:
            contents.append(
                types.Content(role="model" if message.role == "assistant" else "user", parts=parts)
            )
    return contents


def _usage(
    usage: types.GenerateContentResponseUsageMetadata | None,
    model: str,
    *,
    paid_cache_writes: bool,
) -> UsageLine:
    if usage is None:
        return UsageLine(model=model)
    cached = usage.cached_content_token_count or 0
    thoughts = usage.thoughts_token_count or 0
    prompt = usage.prompt_token_count
    output = usage.candidates_token_count
    if output is None and prompt is not None and usage.total_token_count is not None:
        # Blocked prompts can omit candidates entirely but still report the overall total.
        output = (
            usage.total_token_count - prompt - (usage.tool_use_prompt_token_count or 0) - thoughts
        )
    fresh = None if prompt is None else prompt - cached + (usage.tool_use_prompt_token_count or 0)
    # Gemini 4 caches eligible context unasked and does not say how much, so all uncached
    # input is priced at the dearer write rate: the recorded cost is never too low.
    written = fresh if paid_cache_writes else 0
    return UsageLine(
        model=model,
        input_tokens=None if fresh is None else fresh - (written or 0),
        cache_read_tokens=cached,
        cache_write_tokens=written,
        output_tokens=None if output is None else output + thoughts,
        reasoning_tokens=thoughts,
        raw=usage.model_dump(mode="json", exclude_unset=True),
    )


class GeminiLLM:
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
        self._client = genai.Client(
            api_key=api_key,
            vertexai=False,
            http_options=types.HttpOptions(
                retry_options=types.HttpRetryOptions(attempts=1),
                httpx_async_client=http_client(transport),
            ),
        )

    def capabilities(self, model: str) -> Capabilities:
        entry = self._registry.entry(model)
        version = _GENERATION.match(entry.vendor_model)
        if version and (int(version[1]), int(version[2] or 0)) >= (3, 6):
            params = [param for param in entry.capabilities.params if param != "temperature"]
            return entry.capabilities.model_copy(update={"params": params})
        return entry.capabilities

    def quote(self, request: GenerationRequest) -> Money:
        entry = self._registry.entry(request.model)
        # GenerateContent documents a candidate limit and reports billed thoughts separately.
        # Reserve the registered model output ceiling for thoughts as well as the candidate.
        max_billed_output = output_limit(entry, request) + entry.max_output_tokens
        return quote_tokens(
            self._prices, entry.price_ref, request, max_billed_output, datetime.now(UTC)
        )

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        entry = self._registry.entry(request.model)
        caps = self.capabilities(request.model)
        contents = _contents(request, caps)
        timeout = request.deadline if request.deadline is not None else DEFAULT_TIMEOUT_S
        config = types.GenerateContentConfig(
            system_instruction=request.system,
            max_output_tokens=output_limit(entry, request),
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            automatic_continuation=False,
            http_options=types.HttpOptions(timeout=max(1, int(timeout * 1000))),
        )
        if "temperature" in caps.params:
            config.temperature = request.params.temperature
        if "effort" in caps.params and request.params.effort in caps.effort_levels:
            assert request.params.effort is not None
            config.thinking_config = types.ThinkingConfig(
                thinking_level=types.ThinkingLevel(request.params.effort.upper())
            )
        if request.output_schema is not None and caps.structured_output:
            config.response_mime_type = "application/json"
            config.response_json_schema = _schema(request.output_schema)
        if request.tools and caps.native_tools:
            config.tools = [
                types.Tool(
                    function_declarations=[
                        types.FunctionDeclaration(
                            name=tool.name,
                            description=tool.description,
                            parameters_json_schema=tool.input_schema,
                        )
                        for tool in request.tools
                    ]
                )
            ]
        started = time.monotonic()
        try:
            response = await self._client.aio.models.generate_content(
                model=entry.vendor_model,
                contents=contents,
                config=config,
            )
        except errors.APIError as error:
            reason = vendor_reason(error.message, self._key)
            # https://ai.google.dev/gemini-api/docs/billing: 4xx and 5xx replies are not billed.
            # A day's quota does not come back within a run, unlike a per-minute one.
            exhausted = error.code == 429 and "per day" in str(error.message).lower()
            raise request_error(
                _ADAPTER, error.code, reason, free_errors=True, exhausted=exhausted
            ) from None
        except (httpx2.RequestError, ValueError):
            raise request_error(_ADAPTER) from None

        candidate = response.candidates[0] if response.candidates else None
        content = candidate.content if candidate else None
        parts = (content.parts or []) if content else []
        stop = _STOP.get(candidate.finish_reason or "", "other") if candidate else "other"
        if not candidate and response.prompt_feedback and response.prompt_feedback.block_reason:
            stop = "refusal"
        calls = [
            ToolCall(
                id=_tool_id(call, len(request.messages), index),
                name=call.name,
                input=call.args or {},
            )
            for index, part in enumerate(parts)
            if (call := part.function_call) is not None and call.name and stop == "end"
        ]
        if calls:
            stop = "tool_use"
        return GenerationResult(
            content="".join(part.text or "" for part in parts if not part.thought),
            tool_calls=calls,
            stop_reason=stop,
            usage=[
                _usage(
                    response.usage_metadata,
                    entry.vendor_model,
                    paid_cache_writes=(
                        entry.vendor_model.startswith("gemini-4-")
                        and datetime.now(UTC).date() >= _PAID_CACHE_WRITES_START
                    ),
                ),
            ],
            provider_request_id=response.response_id or "",
            latency_ms=int((time.monotonic() - started) * 1000),
            served_model=response.model_version or entry.vendor_model,
            continuation=(
                Continuation(
                    adapter=_ADAPTER, data=content.model_dump(mode="json", exclude_unset=True)
                )
                if content
                else None
            ),
        )
