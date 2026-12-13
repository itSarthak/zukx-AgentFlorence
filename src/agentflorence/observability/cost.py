"""Price list and cost calculation. A missing price blocks; unknown usage stays unknown."""

import hashlib
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml
from pydantic import BaseModel, ConfigDict

from agentflorence.core.errors import PriceMissingError
from agentflorence.core.usage import UsageLine

MILLION = Decimal(1_000_000)
_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


class TokenRates(BaseModel):
    model_config = ConfigDict(extra="forbid")
    input: Decimal
    cache_read: Decimal
    cache_write: Decimal
    output: Decimal


class PeakWindow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    timezone: str = "UTC"
    days: list[str]
    hours: list[tuple[int, int]]
    excluded_dates: list[date] = []

    def covers(self, at: datetime) -> bool:
        local = at.astimezone(ZoneInfo(self.timezone))
        if local.date() in self.excluded_dates or _DAYS[local.weekday()] not in self.days:
            return False
        return any(start <= local.hour < end for start, end in self.hours)


class Price(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ref: str
    currency: str
    effective_from: date
    effective_to: date | None = None
    window: PeakWindow | None = None
    per_million: TokenRates | None = None
    per_1k_characters: Decimal | None = None
    per_audio_minute: Decimal | None = None
    per_request: Decimal | None = None

    def active_on(self, day: date) -> bool:
        return self.effective_from <= day and (
            self.effective_to is None or day <= self.effective_to
        )


@dataclass(frozen=True)
class Cost:
    cost_native: Decimal | None
    currency: str
    cost_usd: Decimal | None
    fx_rate: Decimal | None
    price_version: str


def _product(rate: Decimal, quantity: int | Decimal | None, per: Decimal) -> Decimal | None:
    # An explicit zero rate is free whatever the quantity; otherwise unknown stays unknown.
    if rate == 0:
        return Decimal(0)
    return None if quantity is None else rate * Decimal(quantity) / per


def _native(price: Price, line: UsageLine) -> Decimal | None:
    parts: list[Decimal | None] = []
    if price.per_million:
        rates = price.per_million
        parts += [
            _product(rates.input, line.input_tokens, MILLION),
            _product(rates.cache_read, line.cache_read_tokens, MILLION),
            _product(rates.cache_write, line.cache_write_tokens, MILLION),
            _product(rates.output, line.output_tokens, MILLION),
        ]
    if price.per_1k_characters is not None:
        parts.append(_product(price.per_1k_characters, line.characters, Decimal(1000)))
    if price.per_audio_minute is not None:
        parts.append(_product(price.per_audio_minute, line.audio_seconds, Decimal(60)))
    if price.per_request is not None:
        parts.append(
            _product(
                price.per_request, line.searches if line.searches is not None else 1, Decimal(1)
            )
        )
    known = [p for p in parts if p is not None]
    return sum(known, Decimal(0)) if len(known) == len(parts) else None


class PriceList:
    def __init__(self, version: str, prices: list[Price]) -> None:
        self.version = version
        self.prices = prices

    @classmethod
    def load(cls, path: Path) -> "PriceList":
        text = path.read_bytes()
        data: dict[str, Any] = yaml.safe_load(text)
        digest = hashlib.sha256(text).hexdigest()[:12]
        return cls(f"{data['version']}+{digest}", [Price.model_validate(p) for p in data["prices"]])

    def _active(self, ref: str, at: datetime) -> list[Price]:
        found = [p for p in self.prices if p.ref == ref and p.active_on(at.date())]
        if not found:
            raise PriceMissingError(f"no price for {ref!r} on {at.date()}")
        return found

    def price_for(self, ref: str, at: datetime) -> Price:
        found = self._active(ref, at)
        for price in found:
            if price.window and price.window.covers(at):
                return price
        for price in found:
            if price.window is None:
                return price
        raise PriceMissingError(f"no off-peak price for {ref!r} on {at.date()}")

    def highest(self, ref: str, at: datetime) -> list[Price]:
        """Every price that could apply on the day, for an upper-bound quote."""
        return self._active(ref, at)

    def cost(self, ref: str, line: UsageLine, at: datetime, fx: dict[str, Decimal]) -> Cost:
        price = self.price_for(ref, at)
        native = _native(price, line)
        rate = Decimal(1) if price.currency == "USD" else fx.get(price.currency)
        usd = None
        if native == 0:
            usd = Decimal(0)
        elif native is not None and rate:
            usd = native / rate
        return Cost(
            native,
            price.currency,
            usd,
            None if price.currency == "USD" else rate,
            self.version,
        )
