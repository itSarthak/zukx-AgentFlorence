"""Shared accounting and transport defaults for paid voice calls."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

import httpx

from agentflorence.core.errors import PriceMissingError, ProviderError
from agentflorence.core.money import Money
from agentflorence.observability.cost import PriceList


def http_client(transport: httpx.AsyncBaseTransport | None, *, timeout: float) -> httpx.AsyncClient:
    # Calls can run on separate event loops, so do not retain sockets between calls.
    return httpx.AsyncClient(
        transport=transport
        if transport is not None
        else httpx.AsyncHTTPTransport(
            retries=0,
            trust_env=False,
            limits=httpx.Limits(max_keepalive_connections=0),
        ),
        timeout=timeout,
        follow_redirects=False,
        trust_env=False,
    )


def quote_usage(
    prices: PriceList,
    ref: str,
    field: Literal["per_1k_characters", "per_audio_minute"],
    units: Decimal,
) -> Money:
    per = 1000 if field == "per_1k_characters" else 60
    candidates = []
    for price in prices.highest(ref, datetime.now(UTC)):
        rate = getattr(price, field)
        if rate is None:
            raise PriceMissingError(f"missing {field} for {ref}")
        candidates.append(Money(rate * units / per, price.currency))
    return max(candidates, key=lambda price: price.amount)


def provider_failure(
    provider: str, operation: str, status: int | None = None, reason: str = ""
) -> ProviderError:
    # Only a rejection is explained, with vendor_reason's cut-down text: raw upstream errors
    # may echo headers.
    rejected = status is not None and 400 <= status < 500 and status != 408
    suffix = f" (HTTP {status})" if status is not None else ""
    return ProviderError(
        f"{provider} {operation} failed{suffix}" + (f": {reason}" if reason and rejected else ""),
        billing="unknown",
        outcome_unknown=not rejected,
        retryable=status == 429,
    )
