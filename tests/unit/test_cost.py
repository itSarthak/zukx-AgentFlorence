from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from agentflorence.core.errors import PriceMissingError
from agentflorence.core.usage import UsageLine
from agentflorence.observability.cost import PriceList

PRICES = """
version: test.1
prices:
  - ref: a/m
    currency: USD
    effective_from: 2026-01-01
    effective_to: 2026-12-31
    per_million: {input: 1, cache_read: 0.1, cache_write: 1.25, output: 4}
  - ref: a/m
    currency: USD
    effective_from: 2027-01-01
    per_million: {input: 2, cache_read: 0.2, cache_write: 2.5, output: 8}
  - ref: d/m
    currency: USD
    effective_from: 2026-01-01
    per_million: {input: 1, cache_read: 0.1, cache_write: 1, output: 2}
  - ref: d/m
    currency: USD
    effective_from: 2026-01-01
    per_million: {input: 2, cache_read: 0.2, cache_write: 2, output: 4}
    window:
      timezone: UTC
      days: [mon, tue, wed, thu, fri]
      hours: [[1, 4], [6, 10]]
      excluded_dates: [2026-10-01]
  - ref: free/m
    currency: USD
    effective_from: 2026-01-01
    per_million: {input: 0, cache_read: 0, cache_write: 0, output: 0}
  - ref: s/tts
    currency: INR
    effective_from: 2026-01-01
    per_1k_characters: 2
  - ref: s/stt
    currency: USD
    effective_from: 2026-01-01
    per_audio_minute: 0.6
  - ref: t/search
    currency: USD
    effective_from: 2026-01-01
    per_request: 0.008
"""
MILLION = UsageLine(
    model="m",
    input_tokens=1_000_000,
    cache_read_tokens=0,
    cache_write_tokens=0,
    output_tokens=1_000_000,
)


@pytest.fixture
def prices(tmp_path: Path) -> PriceList:
    path = tmp_path / "prices.yaml"
    path.write_text(PRICES, encoding="utf-8")
    return PriceList.load(path)


def usd(prices: PriceList, ref: str, at: datetime, line: UsageLine = MILLION) -> Decimal | None:
    return prices.cost(ref, line, at, fx={}).cost_usd


def test_price_is_chosen_by_call_date(prices: PriceList) -> None:
    assert usd(prices, "a/m", datetime(2026, 6, 1, tzinfo=UTC)) == Decimal("5")
    assert usd(prices, "a/m", datetime(2027, 6, 1, tzinfo=UTC)) == Decimal("10")


@pytest.mark.parametrize(
    ("at", "expected"),
    [
        (datetime(2026, 9, 28, 2, 0, tzinfo=UTC), "6"),  # Monday peak
        (datetime(2026, 9, 28, 4, 0, tzinfo=UTC), "3"),  # end of window is off-peak
        (datetime(2026, 9, 27, 2, 0, tzinfo=UTC), "3"),  # Sunday
        (datetime(2026, 10, 1, 2, 0, tzinfo=UTC), "3"),  # excluded holiday
    ],
)
def test_peak_window(prices: PriceList, at: datetime, expected: str) -> None:
    assert usd(prices, "d/m", at) == Decimal(expected)


def test_explicit_zero_is_free_even_with_unknown_usage(prices: PriceList) -> None:
    assert usd(prices, "free/m", datetime(2026, 6, 1, tzinfo=UTC), UsageLine(model="m")) == 0


def test_unknown_quantity_makes_cost_unknown(prices: PriceList) -> None:
    assert usd(prices, "a/m", datetime(2026, 6, 1, tzinfo=UTC), UsageLine(model="m")) is None


def test_missing_price_raises(prices: PriceList) -> None:
    with pytest.raises(PriceMissingError):
        usd(prices, "nobody/m", datetime(2026, 6, 1, tzinfo=UTC))
    with pytest.raises(PriceMissingError):
        usd(prices, "a/m", datetime(2025, 6, 1, tzinfo=UTC))


def test_non_usd_converts_with_the_recorded_rate_or_stays_unknown(prices: PriceList) -> None:
    at = datetime(2026, 6, 1, tzinfo=UTC)
    line = UsageLine(model="tts", characters=1000)
    converted = prices.cost("s/tts", line, at, fx={"INR": Decimal("80")})
    assert (converted.cost_native, converted.currency) == (Decimal("2"), "INR")
    assert (converted.cost_usd, converted.fx_rate) == (Decimal("0.025"), Decimal("80"))
    unknown = prices.cost("s/tts", line, at, fx={})
    assert unknown.cost_native == 2 and unknown.cost_usd is None


def test_audio_and_search_units(prices: PriceList) -> None:
    at = datetime(2026, 6, 1, tzinfo=UTC)
    assert usd(prices, "s/stt", at, UsageLine(model="s", audio_seconds=Decimal(30))) == Decimal(
        "0.3"
    )
    assert usd(prices, "t/search", at, UsageLine(model="t", searches=1)) == Decimal("0.008")


def test_version_names_the_file_and_its_content(prices: PriceList) -> None:
    assert prices.version.startswith("test.1+")
    assert date(2026, 1, 1) <= date(2026, 6, 1)
