"""Chat Completions for endpoints that declare their capabilities in the registry."""

import json
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, cast

import httpx2
from openai import APIError, APIStatusError, AsyncOpenAI
from openai.types.chat import ChatCompletion, ChatCompletionMessage, ChatCompletionMessageParam

from agentflorence.core.errors import InvalidInputError, ProviderError, vendor_reason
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
from agentflorence.providers.registry import ModelEntry, Registry

_STOP: dict[str, StopReason] = {
    "stop": "end",
    "tool_calls": "tool_use",
    "length": "max_tokens",
    "content_filter": "refusal",
}


class OpenAICompatLLM:
    """A single key serves one endpoint identity. Use model ids to bind distinct keys."""

    _provider = "openai_compat"

    def __init__(
        self,
        prices: PriceList,
        registry: Registry,
        api_key: str | Mapping[str, str],
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._prices = prices
        self._registry = registry
        entries = [entry for entry in registry.entries.values() if entry.provider == self._provider]
        endpoints = {entry.id: self._endpoint(entry) for entry in entries}
        if isinstance(api_key, str) and (
            len(set(endpoints.values())) > 1 or len({entry.api_key_env for entry in entries}) > 1
        ):
            raise InvalidInputError("supply API keys by model id for distinct endpoint credentials")
        self._clients: dict[str, AsyncOpenAI] = {}
        self._keys: dict[str, str] = {}
        for model_id, endpoint in endpoints.items():
            key = api_key if isinstance(api_key, str) else api_key.get(model_id, "")
            require_key(key)
            self._keys[model_id] = key
            self._clients[model_id] = AsyncOpenAI(
                api_key=key,
                base_url=endpoint,
                max_retries=0,
                http_client=http_client(transport),
            )

    def _endpoint(self, entry: ModelEntry) -> str:
        if not entry.endpoint:
            raise InvalidInputError("compatible models require a configured endpoint")
        return entry.endpoint

    def capabilities(self, model: str) -> Capabilities:
        return self._registry.entry(model).capabilities

    def quote(self, request: GenerationRequest) -> Money:
        entry = self._registry.entry(request.model)
        # A smaller caller limit is only enforceable when the endpoint accepts it.
        limit = (
            output_limit(entry, request)
            if "max_output_tokens" in entry.capabilities.params
            else entry.max_output_tokens
        )
        # Instructions an adapter adds to the system prompt are input too.
        added = len(self._system(request).encode()) - len(request.system.encode())
        return quote_tokens(
            self._prices,
            entry.price_ref,
            request,
            limit,
            datetime.now(UTC),
            input_overhead=added,
        )

    def _options(self, request: GenerationRequest, entry: ModelEntry) -> dict[str, Any]:
        caps = entry.capabilities
        options: dict[str, Any] = {}
        if "max_output_tokens" in caps.params:
            options["max_tokens"] = output_limit(entry, request)
        if "temperature" in caps.params and request.params.temperature is not None:
            options["temperature"] = request.params.temperature
        if "effort" in caps.params and request.params.effort in caps.effort_levels:
            options["reasoning_effort"] = request.params.effort
        if request.output_schema is not None and caps.structured_output:
            options["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "result", "schema": request.output_schema},
            }
        if request.tools and caps.native_tools:
            options["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.input_schema,
                    },
                }
                for tool in request.tools
            ]
        return options

    def _system(self, request: GenerationRequest) -> str:
        return request.system

    def _messages(
        self, request: GenerationRequest, caps: Capabilities
    ) -> list[ChatCompletionMessageParam]:
        messages: list[dict[str, Any]] = [{"role": "system", "content": self._system(request)}]
        parts: list[dict[str, Any]] = []

        def flush(role: str) -> None:
            if not parts:
                return
            content = (
                parts.copy()
                if any(p["type"] == "image_url" for p in parts)
                else "\n".join(p["text"] for p in parts)
            )
            messages.append({"role": role, "content": content})
            parts.clear()

        for message in request.messages:
            for part in message.content:
                if part.type == "text":
                    parts.append({"type": "text", "text": part.text})
                elif part.type == "image" and caps.image_input:
                    parts.append(
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:{part.media_type};base64,{part.data}"},
                        }
                    )
                elif part.type == "tool_result" and caps.native_tools:
                    flush(message.role)
                    messages.append(
                        {"role": "tool", "tool_call_id": part.id, "content": part.content}
                    )
                elif part.type == "continuation":
                    replay(part, self._provider)
                    flush(message.role)
                    if caps.native_tools or "tool_calls" not in part.data:
                        messages.append(part.data)
            flush(message.role)
        # DeepSeek's reasoning_content travels alongside the standard assistant fields.
        return cast(list[ChatCompletionMessageParam], messages)

    def _usage(self, response: ChatCompletion, model: str) -> UsageLine:
        usage = getattr(response, "usage", None)
        if usage is None:
            return UsageLine(model=model)
        prompt = getattr(usage, "prompt_tokens", None)
        prompt_details = getattr(usage, "prompt_tokens_details", None)
        read = getattr(prompt_details, "cached_tokens", None)
        details = getattr(usage, "completion_tokens_details", None)
        return UsageLine(
            model=model,
            input_tokens=prompt - read if prompt is not None and read is not None else None,
            cache_read_tokens=read,
            cache_write_tokens=0,
            output_tokens=getattr(usage, "completion_tokens", None),
            reasoning_tokens=details.reasoning_tokens if details is not None else None,
            raw=usage.model_dump(mode="json", exclude_unset=True),
        )

    def _assistant(self, message: ChatCompletionMessage) -> dict[str, Any]:
        return message.model_dump(
            mode="json", include={"role", "content", "tool_calls"}, exclude_unset=True
        )

    def _status_error(self, status: int, reason: str) -> ProviderError:
        return request_error(self._provider, status, reason)

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        entry = self._registry.entry(request.model)
        client = self._clients[entry.id]
        messages = self._messages(request, entry.capabilities)
        started = time.monotonic()
        try:
            response = await client.chat.completions.create(
                model=entry.vendor_model,
                messages=messages,
                timeout=request.deadline if request.deadline is not None else DEFAULT_TIMEOUT_S,
                extra_body=self._options(request, entry),
            )
        except APIStatusError as error:
            reason = vendor_reason(error.body, self._keys[entry.id])
            raise self._status_error(error.status_code, reason) from None
        except (APIError, httpx2.RequestError, ValueError):
            raise request_error(self._provider) from None

        served_model = getattr(response, "model", None) or entry.vendor_model
        # Compatible deployments can report a revision that has no independent price.
        usage = self._usage(response, entry.vendor_model)
        has_usage = getattr(response, "usage", None) is not None
        if not getattr(response, "choices", None):
            if has_usage:
                raise ProviderError(
                    f"{self._provider} returned no completion",
                    billing="billed",
                    usage=[(usage, entry.price_ref)],
                )
            raise request_error(self._provider)

        choice = response.choices[0]
        message = choice.message
        stop = "refusal" if message.refusal else _STOP.get(choice.finish_reason, "other")
        tool_calls: list[ToolCall] = []
        if stop == "tool_use" and entry.capabilities.native_tools:
            for call in message.tool_calls or []:
                if call.type != "function":
                    continue
                try:
                    args = json.loads(call.function.arguments)
                except ValueError:
                    args = None
                if not isinstance(args, dict):
                    raise ProviderError(
                        f"{self._provider} returned invalid tool arguments",
                        billing="billed" if has_usage else "unknown",
                        usage=[(usage, entry.price_ref)],
                    )
                tool_calls.append(ToolCall(id=call.id, name=call.function.name, input=args))
        return GenerationResult(
            content=message.content or "",
            tool_calls=tool_calls,
            stop_reason=stop,
            usage=[usage],
            provider_request_id=response._request_id or response.id,
            latency_ms=int((time.monotonic() - started) * 1000),
            served_model=served_model,
            continuation=Continuation(adapter=self._provider, data=self._assistant(message)),
        )
