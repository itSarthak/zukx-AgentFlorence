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


def request_error(
    provider: str,
    status: int | None = None,
    reason: str = "",
    *,
    free_errors: bool = False,
    exhausted: bool = False,
) -> ProviderError:
    """free_errors: the provider states it does not bill a request it answers with an error."""
    if status is None or status < 400:
        return ProviderError(
            f"{provider} did not return a complete result",
            billing="unknown",
            retryable=True,
            outcome_unknown=True,
        )
    # Only a rejection is explained: it is the case the user can act on. reason comes from
    # vendor_reason, because raw vendor text can hold headers or credentials.
    suffix = f": {reason}" if reason and status < 500 else ""
    return ProviderError(
        f"{provider} returned HTTP {status}{suffix}",
        billing="not_billed" if free_errors else "unknown",
        retryable=not exhausted and (status in (408, 429) or status >= 500),
        outcome_unknown=not free_errors and (status == 408 or status >= 500),
    )
