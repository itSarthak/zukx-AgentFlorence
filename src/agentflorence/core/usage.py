"""Token normalisation (data-model.md). Unknown stays None; it is never counted as zero."""

from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field


class UsageLine(BaseModel):
    """What one model billed for one call. None means the provider did not report it."""

    model: str
    input_tokens: int | None = None
    cache_read_tokens: int | None = None
    cache_write_tokens: int | None = None
    output_tokens: int | None = None
    reasoning_tokens: int | None = None
    characters: int | None = None
    audio_seconds: Decimal | None = None
    searches: int | None = None
    raw: dict[str, Any] = Field(default_factory=dict)


class Total(BaseModel):
    value: int | None
    incomplete: bool


class MoneyTotal(BaseModel):
    value: Decimal | None
    incomplete: bool


def _strict_sum(parts: Iterable[int | None]) -> int | None:
    total = 0
    for part in parts:
        if part is None:
            return None
        total += part
    return total


def input_total(line: UsageLine) -> int | None:
    return _strict_sum((line.input_tokens, line.cache_read_tokens, line.cache_write_tokens))


def total_tokens(line: UsageLine) -> int | None:
    # reasoning_tokens is a subset of output_tokens, so adding it would count it twice.
    return _strict_sum((input_total(line), line.output_tokens))


def sum_known(values: Iterable[int | None]) -> Total:
    items = list(values)
    known = [v for v in items if v is not None]
    incomplete = len(known) != len(items)
    return Total(value=sum(known) if known or not incomplete else None, incomplete=incomplete)


def sum_money(values: Iterable[Decimal | None]) -> MoneyTotal:
    items = list(values)
    known = [v for v in items if v is not None]
    incomplete = len(known) != len(items)
    value = sum(known, Decimal(0)) if known or not incomplete else None
    return MoneyTotal(value=value, incomplete=incomplete)
