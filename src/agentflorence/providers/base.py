"""The contract every language model adapter meets (contracts/providers.md)."""

import json
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal, Protocol

from pydantic import BaseModel, Field

from agentflorence.core.errors import PriceMissingError
from agentflorence.core.money import Money
from agentflorence.core.run_config import ModelParams
from agentflorence.core.usage import UsageLine
from agentflorence.observability.cost import PriceList

StopReason = Literal["end", "tool_use", "max_tokens", "refusal", "other"]
IMAGE_TOKENS_UPPER_BOUND = 5000


class TextPart(BaseModel):
    type: Literal["text"] = "text"
    text: str


class ImagePart(BaseModel):
    type: Literal["image"] = "image"
    media_type: str = "image/png"
    data: str  # base64


class ToolResultPart(BaseModel):
    type: Literal["tool_result"] = "tool_result"
    id: str
    content: str
    is_error: bool = False


class Continuation(BaseModel):
    """Opaque state owned by one adapter. The loop passes it back unchanged and never reads it."""

    type: Literal["continuation"] = "continuation"
    adapter: str
    version: int = 1
    data: Any


Part = Annotated[TextPart | ImagePart | ToolResultPart | Continuation, Field(discriminator="type")]


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: list[Part]


class ToolSpec(BaseModel):
    name: str
    description: str
    input_schema: dict[str, Any]


class ToolCall(BaseModel):
    id: str
    name: str
    input: dict[str, Any]


class GenerationRequest(BaseModel):
    model: str
    system: str
    messages: list[Message]
    output_schema: dict[str, Any] | None = None
    tools: list[ToolSpec] = Field(default_factory=list)
    params: ModelParams = Field(default_factory=ModelParams)
    correlation_id: str
    call_key: str
    deadline: float | None = None  # seconds

    def journal_bytes(self) -> bytes:
        """What identifies the request: tracing ids are excluded so a replay matches."""
        return json.dumps(
            self.model_dump(mode="json", exclude={"correlation_id", "call_key", "deadline"}),
            sort_keys=True,
        ).encode()


class GenerationResult(BaseModel):
    content: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    stop_reason: StopReason
    usage: list[UsageLine]
    provider_request_id: str
    latency_ms: int
    served_model: str
    continuation: Continuation | None = None


class Capabilities(BaseModel):
    image_input: bool
    native_tools: bool
    structured_output: bool
    params: list[str] = Field(default_factory=lambda: ["max_output_tokens"])
    effort_levels: list[str] = Field(default_factory=list)


class LLMProvider(Protocol):
    def capabilities(self, model: str) -> Capabilities: ...

    def quote(self, request: GenerationRequest) -> Money: ...

    async def generate(self, request: GenerationRequest) -> GenerationResult: ...


def input_upper_bound(request: GenerationRequest) -> int:
    """One token per byte bounds any tokenizer; images are bounded separately."""
    images = sum(p.type == "image" for m in request.messages for p in m.content)
    text = request.model_copy(
        update={
            "messages": [
                m.model_copy(update={"content": [p for p in m.content if p.type != "image"]})
                for m in request.messages
            ]
        }
    )
    return len(text.journal_bytes()) + images * IMAGE_TOKENS_UPPER_BOUND


def quote_tokens(
    prices: PriceList,
    ref: str,
    request: GenerationRequest,
    max_output: int,
    at: datetime,
    *,
    input_overhead: int = 0,
) -> Money:
    # The dearest rate may apply to the entire input or to a peak window.
    candidates = prices.highest(ref, at)
    max_input = input_upper_bound(request) + input_overhead
    worst = Decimal(0)
    currency = "USD"
    for price in candidates:
        rates = price.per_million
        if rates is None:
            raise PriceMissingError(f"no token price for {ref!r} on {at.date()}")
        amount = (
            max_input * max(rates.input, rates.cache_read, rates.cache_write)
            + max_output * rates.output
        ) / Decimal(1_000_000)
        if amount >= worst:
            worst, currency = amount, price.currency
    return Money(worst, currency)
