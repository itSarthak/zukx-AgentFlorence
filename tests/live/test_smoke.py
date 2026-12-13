"""Opt-in provider probes. Quotes are computed locally, even without any credentials."""

import asyncio
import os
from decimal import Decimal
from pathlib import Path

import pytest

from agentflorence.audio.base import SpeechRequest, Transcriber, TTSProvider
from agentflorence.audio.elevenlabs import ElevenLabsTranscriber, ElevenLabsTTS
from agentflorence.audio.fake import wav_seconds
from agentflorence.audio.sarvam import SarvamTranscriber, SarvamTTS
from agentflorence.core.money import Money
from agentflorence.core.run_config import ModelParams
from agentflorence.core.settings import Settings
from agentflorence.core.voice import VOICES
from agentflorence.observability.cost import PriceList
from agentflorence.providers.base import GenerationRequest, Message, TextPart
from agentflorence.providers.registry import Registry
from agentflorence.workflow.services import fx_rates, model_providers

pytestmark = pytest.mark.live
CONFIRM_HELP = "Set CONFIRM=1 to send the listed requests."
SAMPLE = "Good morning. This is a brief narration check."
CAP_USD = Decimal("0.50")


def _usd(quote: Money, settings: Settings) -> Decimal:
    rate = Decimal(1) if quote.currency == "USD" else fx_rates(settings).get(quote.currency)
    if rate is None or not rate.is_finite() or rate <= 0:
        pytest.fail(f"set INR_PER_USD to quote {quote.currency} costs")
    return quote.amount / rate


def _approve(
    request: pytest.FixtureRequest,
    confirmed: bool,
    total: Decimal,
) -> None:
    print(f"Expected cost (conservative quote): US${total:.6f}", flush=True)
    if not confirmed:
        pytest.skip(CONFIRM_HELP)
    if total > CAP_USD:
        pytest.fail("smoke quote exceeds US$0.50; select a single model")
    request.getfixturevalue("socket_enabled")


async def _voice_smoke(
    request: pytest.FixtureRequest,
    provider: str,
    model: str,
    prices: PriceList,
    settings: Settings,
    confirmed: bool,
) -> None:
    option = VOICES[provider]
    model = model or option.default_model
    assert model in option.models, f"unknown {provider} voice model"
    key_name = option.key or ""
    key = os.getenv(key_name, "").strip() if confirmed else "quote-only"
    voice_id = os.getenv("SMOKE_VOICE_ID", "default").strip()
    tts: TTSProvider
    stt: Transcriber
    if provider == "sarvam":
        tts, stt = SarvamTTS(prices, key, model=model), SarvamTranscriber(prices, key)
    else:
        tts, stt = ElevenLabsTTS(prices, key, model=model), ElevenLabsTranscriber(prices, key)
    sample = SpeechRequest(
        text=SAMPLE,
        voice_id=voice_id,
        model=model,
        correlation_id="live-smoke",
        call_key="smoke-tts",
    )
    # The real length is unknown until synthesis. Cap transcription at the REST limit.
    total = _usd(tts.quote(sample), settings) + _usd(stt.quote(30), settings)
    _approve(request, confirmed, total)
    assert key, f"missing {key_name}"
    if provider == "elevenlabs":
        assert voice_id and voice_id != "default", "set SMOKE_VOICE_ID to an ElevenLabs voice ID"
    speech = await tts.synthesize(sample)
    assert speech.characters > 0 and 0 < wav_seconds(speech.wav) <= 30
    transcript = await stt.transcribe(speech.wav, sample.language)
    assert transcript.text.strip() and transcript.words


def text_probe(
    registry: Registry, provider: str, model: str
) -> tuple[Registry, list[GenerationRequest]]:
    """One tiny request per chosen model. The output ceiling is cut down so the quote is too."""
    entries = [
        entry.model_copy(update={"max_output_tokens": 256})
        for entry in registry.entries.values()
        if entry.provider == provider and provider != "fake" and (not model or model == entry.id)
    ]
    assert entries, "select a registered live provider and model"
    requests = [
        GenerationRequest(
            model=entry.id,
            system="Respond with a brief greeting.",
            messages=[Message(role="user", content=[TextPart(text="Hello.")])],
            params=ModelParams(max_output_tokens=128),
            correlation_id="live-smoke",
            call_key=f"smoke-{entry.id}",
            deadline=120,
        )
        for entry in entries
    ]
    return Registry(entries, entries[0].id, registry.digest), requests


@pytest.mark.asyncio
async def test_smoke(request: pytest.FixtureRequest) -> None:
    provider = os.getenv("SMOKE_PROVIDER", "anthropic")
    model = os.getenv("SMOKE_MODEL", "")
    confirmed = os.getenv("CONFIRM") == "1"
    settings = Settings(provider_mode="live")
    config = Path(settings.config_dir)
    prices = PriceList.load(config / "prices.yaml")
    if provider in VOICES and provider != "fake":
        await _voice_smoke(request, provider, model, prices, settings, confirmed)
        return

    registry, requests = text_probe(Registry.load(config / "models.yaml"), provider, model)
    entries = list(registry.entries.values())
    # A quote uses local pricing. An actual key is read only after the owner opted in.
    names = {entry.key_name for entry in entries if entry.key_name}
    quotes = model_providers(settings, prices, registry, dict.fromkeys(names, "quote-only"))
    total = sum(
        (_usd(quotes.for_model(req.model).quote(req), settings) for req in requests), Decimal(0)
    )
    _approve(request, confirmed, total)
    keys = {name: os.getenv(name, "").strip() for name in names}
    assert all(keys.values()), "the selected models need their worker API keys"
    providers = model_providers(settings, prices, registry, keys)
    for req in requests:
        result = await asyncio.wait_for(providers.for_model(req.model).generate(req), timeout=120)
        assert result.served_model and result.usage
