"""DeepSeek's Chat Completions extensions for thinking and cache accounting."""

import json
from typing import Any

from openai.types.chat import ChatCompletion, ChatCompletionMessage

from agentflorence.core.errors import ProviderError
from agentflorence.core.usage import UsageLine
from agentflorence.providers.base import Capabilities, GenerationRequest
from agentflorence.providers.openai_compat import OpenAICompatLLM
from agentflorence.providers.registry import ModelEntry


class DeepSeekLLM(OpenAICompatLLM):
    _provider = "deepseek"

    def _endpoint(self, entry: ModelEntry) -> str:
        return "https://api.deepseek.com"

    def capabilities(self, model: str) -> Capabilities:
        return super().capabilities(model).model_copy(update={"structured_output": False})

    def _options(self, request: GenerationRequest, entry: ModelEntry) -> dict[str, Any]:
        options = super()._options(request, entry)
        if request.output_schema is not None:
            options["response_format"] = {"type": "json_object"}
        # Thinking is on by default. A sampling-only request explicitly selects non-thinking mode.
        if "reasoning_effort" in options:
            options.pop("temperature", None)
        elif "temperature" in options:
            options["reasoning_effort"] = "none"
        elif request.tools:
            # The default is "high", which can spend the whole reply limit before any code.
            options["reasoning_effort"] = "low"
        return options

    def _system(self, request: GenerationRequest) -> str:
        # JSON mode takes no schema, and the API requires the word JSON in the instructions.
        if request.output_schema is not None:
            schema = json.dumps(request.output_schema)
            return (
                f"{request.system}\nReturn a JSON object that matches this JSON Schema:\n{schema}"
            )
        return request.system

    def _assistant(self, message: ChatCompletionMessage) -> dict[str, Any]:
        assistant = super()._assistant(message)
        if message.model_extra and "reasoning_content" in message.model_extra:
            assistant["reasoning_content"] = message.model_extra["reasoning_content"]
        return assistant

    def _usage(self, response: ChatCompletion, model: str) -> UsageLine:
        usage = getattr(response, "usage", None)
        if usage is None:
            return UsageLine(model=model)
        details = getattr(usage, "completion_tokens_details", None)
        raw = usage.model_dump(mode="json", exclude_unset=True)
        return UsageLine(
            model=model,
            input_tokens=raw.get("prompt_cache_miss_tokens"),
            cache_read_tokens=raw.get("prompt_cache_hit_tokens"),
            cache_write_tokens=0,
            output_tokens=raw.get("completion_tokens"),
            reasoning_tokens=details.reasoning_tokens if details is not None else None,
            raw=raw,
        )

    def _status_error(self, status: int, reason: str) -> ProviderError:
        if status == 402:
            # DeepSeek rejects calls without sufficient balance before generation.
            suffix = f": {reason}" if reason else ""
            return ProviderError(f"deepseek returned HTTP 402{suffix}", billing="not_billed")
        return super()._status_error(status, reason)
