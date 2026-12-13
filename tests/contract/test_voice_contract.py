"""Every voice and transcription adapter passes this suite."""

import asyncio
import base64
import io
import json
import wave
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from agentflorence.audio.base import SpeechRequest, Transcriber, TTSProvider
from agentflorence.audio.fake import FakeTranscriber, FakeTTS
from agentflorence.core.errors import PriceMissingError, ProviderError
from agentflorence.core.money import Money
from agentflorence.observability.cost import Price, PriceList

TEXT = "Your laptop has eight cores. A cloud server shares sixty four."
FIXTURES = Path(__file__).parents[1] / "fixtures" / "providers"
PRICES = PriceList(
    "fixture",
    [
        Price(
            ref=f"{provider}/{model}",
            currency=currency,
            effective_from=date(2020, 1, 1),
            per_1k_characters=Decimal(characters) if characters else None,
            per_audio_minute=Decimal(minutes) if minutes else None,
        )
        for provider, model, currency, characters, minutes in [
            ("sarvam", "bulbul:v4-flash", "INR", "2", ""),
            ("sarvam", "bulbul:v3", "INR", "3", ""),
            ("sarvam", "saaras:v4", "INR", "", "0.49"),
            ("elevenlabs", "eleven_multilingual_v2", "USD", "0.08", ""),
            ("elevenlabs", "eleven_v4", "USD", "0.08", ""),
            ("elevenlabs", "scribe_v3", "USD", "", "0.003333333333333333333333333333"),
        ]
    ],
)


def fake() -> tuple[TTSProvider, Transcriber]:
    return FakeTTS(), FakeTranscriber()


def _response(provider: str, kind: str) -> httpx.Response:
    body = json.loads((FIXTURES / f"{provider}_{kind}.json").read_text())
    if kind == "tts":
        pcm = bytes(25 * 24_000 * 2)
        if provider == "elevenlabs":
            body["audio_base64"] = base64.b64encode(pcm).decode()
        else:
            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as wav:
                wav.setparams((1, 2, 24_000, 0, "NONE", "not compressed"))
                wav.writeframes(pcm)
            body["audios"] = [base64.b64encode(buffer.getvalue()).decode()]
    return httpx.Response(200, json=body)


def _sarvam_transport(req: httpx.Request) -> httpx.Response:
    if req.url.path == "/text-to-speech":
        body = json.loads(req.content)
        model = body["model"]
        assert model in {"bulbul:v4-flash", "bulbul:v3"}
        assert body == {
            "text": TEXT,
            "language_code": "en-IN",
            "model": model,
            "speaker": "shubh_en_narration" if model == "bulbul:v4-flash" else "shubh",
            "pace": 1.3,
            "output_audio_codec": "wav",
        }
        return _response("sarvam", "tts")
    assert req.url.path == "/speech-to-text"
    _assert_upload(req, model="saaras:v4", language_code="en-IN", timestamp_granularity="word")
    assert b'name="with_timestamps"' not in req.content
    return _response("sarvam", "stt")


def _elevenlabs_transport(req: httpx.Request) -> httpx.Response:
    if req.url.path == "/v1/text-to-speech/v/with-timestamps":
        assert dict(req.url.params) == {"output_format": "pcm_24000"}
        body = json.loads(req.content)
        model = body["model_id"]
        assert model in {"eleven_v4", "eleven_multilingual_v2"}
        settings = {"stability": 0.5, "similarity_boost": 0.75}
        if model == "eleven_multilingual_v2":
            settings.update(style=0.2, speed=1.1)
        assert body == {
            "text": TEXT,
            "model_id": model,
            "voice_settings": settings,
            **({"language_code": "en"} if model != "eleven_multilingual_v2" else {}),
        }
        return _response("elevenlabs", "tts")
    assert req.url.path == "/v1/speech-to-text"
    _assert_upload(req, model_id="scribe_v3", language_code="en", timestamps_granularity="word")
    return _response("elevenlabs", "stt")


def _assert_upload(req: httpx.Request, **fields: str) -> None:
    for field, value in fields.items():
        assert f'name="{field}"\r\n\r\n{value}\r\n'.encode() in req.content
    assert b'name="file"; filename="narration.wav"' in req.content
    assert b"Content-Type: audio/wav\r\n\r\nRIFF" in req.content


def sarvam() -> tuple[TTSProvider, Transcriber]:
    from agentflorence.audio.sarvam import SarvamTranscriber, SarvamTTS

    transport = httpx.MockTransport(_sarvam_transport)
    return (
        SarvamTTS(PRICES, "", transport=transport),
        SarvamTranscriber(PRICES, "", transport=transport),
    )


def elevenlabs() -> tuple[TTSProvider, Transcriber]:
    from agentflorence.audio.elevenlabs import ElevenLabsTranscriber, ElevenLabsTTS

    transport = httpx.MockTransport(_elevenlabs_transport)
    return (
        ElevenLabsTTS(PRICES, "", transport=transport),
        ElevenLabsTranscriber(PRICES, "", transport=transport),
    )


ADAPTERS: list[Callable[[], tuple[TTSProvider, Transcriber]]] = [fake, sarvam, elevenlabs]


@pytest.fixture(params=ADAPTERS, ids=lambda f: f.__name__)
def voice(request: pytest.FixtureRequest) -> tuple[TTSProvider, Transcriber]:
    made: tuple[TTSProvider, Transcriber] = request.param()
    return made


def request() -> SpeechRequest:
    return SpeechRequest(
        text=TEXT,
        voice_id="v",
        pace=1.3,
        stability=0.5,
        settings={"similarity": 0.75, "style": 0.2, "speed": 1.1, "unsupported": 19},
        correlation_id="c",
        call_key="k",
    )


def _request_for(tts: TTSProvider) -> SpeechRequest:
    req = request()
    if tts.name == "sarvam":
        req.voice_id = "shubh_en_narration"
    return req


def test_synthesis_returns_wav_and_characters_billed(
    voice: tuple[TTSProvider, Transcriber],
) -> None:
    tts, stt = voice
    req = _request_for(tts)
    assert tts.quote(req).amount >= 0
    assert stt.quote(25.0).amount >= 0
    if tts.name == "sarvam":
        assert tts.quote(req) == Money(Decimal(len(TEXT)) * Decimal("0.002"), "INR")
        assert stt.quote(25.0) == Money(Decimal("0.49") * 25 / 60, "INR")
    speech = asyncio.run(tts.synthesize(req))
    with wave.open(io.BytesIO(speech.wav)) as handle:
        assert handle.getnframes() / handle.getframerate() == pytest.approx(25.0, abs=0.01)
    assert speech.characters == len(TEXT)
    if tts.name == "elevenlabs":
        assert speech.timings is not None
        assert [w.text for w in speech.timings] == TEXT.split()
        assert (speech.timings[0].start, speech.timings[0].end) == (0, 0.8)
        assert speech.timings[1].start == 1
    else:
        assert speech.timings is None


def test_transcript_words_have_one_shape(voice: tuple[TTSProvider, Transcriber]) -> None:
    from agentflorence.audio.align import align_words

    tts, stt = voice
    speech = asyncio.run(tts.synthesize(_request_for(tts)))
    transcript = asyncio.run(stt.transcribe(speech.wav, "en-IN"))
    assert [w.text for w in transcript.words] == transcript.text.split()
    for timings in [transcript.words, speech.timings]:
        if timings is None:
            continue
        words = align_words(TEXT, timings, 25)
        assert [w.text for w in words] == TEXT.split()
        end = 0.0
        for word in words:
            assert set(word.model_dump()) == {"text", "start", "end"}
            assert end <= word.start < word.end <= 25.0
            end = word.end


def test_synthesis_is_deterministic(voice: tuple[TTSProvider, Transcriber]) -> None:
    tts, _ = voice
    req = _request_for(tts)
    first = asyncio.run(tts.synthesize(req))
    assert asyncio.run(tts.synthesize(req)).wav == first.wav


async def test_sarvam_v3_uses_its_own_price_and_supports_pace() -> None:
    from agentflorence.audio.sarvam import SarvamTTS

    tts = SarvamTTS(PRICES, "", model="bulbul:v3", transport=httpx.MockTransport(_sarvam_transport))
    req = request().model_copy(update={"voice_id": "shubh", "model": "bulbul:v3"})
    assert tts.quote(req) == Money(Decimal(len(TEXT)) * Decimal("0.003"), "INR")
    assert (await tts.synthesize(req)).timings is None
    with pytest.raises(ValueError):
        await tts.synthesize(req.model_copy(update={"pace": 2.01}))


async def test_elevenlabs_v4_sends_only_stability_and_similarity() -> None:
    from agentflorence.audio.elevenlabs import ElevenLabsTTS

    tts = ElevenLabsTTS(
        PRICES, "", model="eleven_v4", transport=httpx.MockTransport(_elevenlabs_transport)
    )
    assert (await tts.synthesize(request())).timings


def test_missing_character_rate_blocks_the_quote() -> None:
    from agentflorence.audio.sarvam import SarvamTTS

    price = PRICES.prices[0].model_copy(update={"per_1k_characters": None})
    with pytest.raises(PriceMissingError):
        SarvamTTS(PriceList("broken", [price]), "").quote(request())


@pytest.mark.parametrize("provider", ["sarvam", "elevenlabs"])
@pytest.mark.parametrize("kind", ["tts", "stt"])
@pytest.mark.parametrize("failure", ["timeout", "503", "bad_json"])
async def test_provider_failure_is_sanitized_and_dispatched_once(
    provider: str, kind: str, failure: str
) -> None:
    from agentflorence.audio.elevenlabs import ElevenLabsTranscriber, ElevenLabsTTS
    from agentflorence.audio.sarvam import SarvamTranscriber, SarvamTTS

    calls = 0
    private_text = "private upstream detail"

    def fail(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if failure == "timeout":
            raise httpx.ReadTimeout(private_text, request=req)
        if failure == "bad_json":
            return httpx.Response(200, content=private_text)
        return httpx.Response(503, json={"error": {"message": private_text}})

    transport = httpx.MockTransport(fail)
    tts: TTSProvider
    stt: Transcriber
    if provider == "sarvam":
        tts, stt = (
            SarvamTTS(PRICES, "", transport=transport),
            SarvamTranscriber(PRICES, "", transport=transport),
        )
    else:
        tts, stt = (
            ElevenLabsTTS(PRICES, "", transport=transport),
            ElevenLabsTranscriber(PRICES, "", transport=transport),
        )
    wav = (
        await FakeTTS().synthesize(
            request().model_copy(update={"settings": {"fake_duration_s": 1}})
        )
    ).wav
    with pytest.raises(ProviderError) as info:
        if kind == "tts":
            await tts.synthesize(_request_for(tts))
        else:
            await stt.transcribe(wav, "en-IN")
    assert calls == 1
    assert info.value.billing == "unknown"
    assert info.value.outcome_unknown
    assert private_text not in str(info.value)
    assert info.value.__suppress_context__


@pytest.mark.parametrize("name", ["sarvam", "elevenlabs"])
async def test_a_rejected_voice_request_says_why_without_leaking_the_key(name: str) -> None:
    from agentflorence.audio.elevenlabs import ElevenLabsTTS
    from agentflorence.audio.sarvam import SarvamTTS

    bodies = {
        "sarvam": {"error": {"message": "Unknown speaker, key voice-secret", "code": "x"}},
        "elevenlabs": {"detail": {"message": "Unknown speaker, key voice-secret"}},
    }
    transport = httpx.MockTransport(lambda _: httpx.Response(400, json=bodies[name]))
    adapter: TTSProvider = (
        SarvamTTS(PRICES, "voice-secret", transport=transport)
        if name == "sarvam"
        else ElevenLabsTTS(PRICES, "voice-secret", transport=transport)
    )
    request = SpeechRequest(text=TEXT, voice_id="v", correlation_id="c", call_key="k")
    with pytest.raises(ProviderError) as raised:
        await adapter.synthesize(request)
    assert str(raised.value).endswith("(HTTP 400): Unknown speaker, key [key]")


async def test_sarvam_transcribes_long_audio_in_pieces_cut_at_a_pause() -> None:
    from agentflorence.audio.sarvam import SarvamTranscriber

    rate = 8_000
    loud = (b"\x00\x40\x00\xc0") * (rate // 2)  # one second of signal
    quiet = bytes(rate * 2)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(loud * 18 + quiet + loud * 14)  # 33 s with one pause at 18-19 s
    sent: list[float] = []

    def reply(request: httpx.Request) -> httpx.Response:
        body = request.content
        with wave.open(io.BytesIO(body[body.index(b"RIFF") :])) as piece:
            sent.append(piece.getnframes() / piece.getframerate())
        word = {"text": f"part{len(sent)}", "start": 0.5, "end": 1.0}
        return httpx.Response(200, json={"transcript": word["text"], "words": [word]})

    adapter = SarvamTranscriber(PRICES, "key", transport=httpx.MockTransport(reply))
    heard = await adapter.transcribe(buffer.getvalue(), "en-IN")

    # The instant endpoint refuses more than 30 s, and a cut mid-word would garble that word.
    assert len(sent) == 2 and all(seconds <= 30 for seconds in sent)
    assert 18 <= sent[0] <= 19 and sum(sent) == pytest.approx(33)
    assert heard.text == "part1 part2"
    assert [word.start for word in heard.words] == pytest.approx([0.5, sent[0] + 0.5])
