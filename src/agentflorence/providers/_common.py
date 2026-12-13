"""The transports must remain safe across the worker's short-lived event loops."""

import httpx2

from agentflorence.core.errors import InvalidInputError, ProviderError
from agentflorence.providers.base import Continuation, GenerationRequest
from agentflorence.providers.registry import ModelEntry

DEFAULT_TIMEOUT_S = 120.0


def http_client(transport: httpx2.AsyncBaseTransport | None) -> httpx2.AsyncClient:
    # The worker uses asyncio.run per call, so idle sockets cannot be reused across calls.
    return httpx2.AsyncClient(
        transport=transport,
        limits=httpx2.Limits(max_keepalive_connections=0),
        timeout=DEFAULT_TIMEOUT_S,
        follow_redirects=False,
        trust_env=False,
    )


def require_key(api_key: str) -> None:
    if not api_key.strip():
        raise InvalidInputError("a provider API key is required")


def output_limit(entry: ModelEntry, request: GenerationRequest) -> int:
    return min(request.params.max_output_tokens or entry.max_output_tokens, entry.max_output_tokens)


def replay(part: Continuation, adapter: str) -> None:
    if part.adapter != adapter or part.version != 1:
        raise InvalidInputError("incompatible model continuation")


def request_error(provider: str, status: int | None = None) -> ProviderError:
    # Vendor exception text can include headers, body data or a URL with credentials.
    if status is None or status < 400:
        return ProviderError(
            f"{provider} did not return a complete result",
            billing="unknown",
            retryable=True,
            outcome_unknown=True,
        )
    return ProviderError(
        f"{provider} returned HTTP {status}",
        billing="unknown",
        retryable=status in (408, 429) or status >= 500,
        outcome_unknown=status == 408 or status >= 500,
    )
