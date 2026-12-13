"""ElevenLabs synthesis with timings and Scribe word transcription."""

import asyncio
import base64
import subprocess
from decimal import Decimal

import httpx
from elevenlabs.client import AsyncElevenLabs
from elevenlabs.core.api_error import ApiError
from elevenlabs.core.parse_error import ParsingError
from elevenlabs.text_to_speech.client import OMIT
from elevenlabs.types import CharacterAlignmentResponseModel, SpeechToTextChunkResponseModel
from elevenlabs.types import VoiceSettings as ElevenVoiceSettings

from agentflorence.audio._provider import http_client, provider_failure, quote_usage
from agentflorence.audio.base import SpeechAudio, SpeechRequest, Transcript, Word, speech_usage
from agentflorence.audio.process import pcm24k_to_wav
from agentflorence.core.errors import ProviderError, vendor_reason
from agentflorence.core.money import Money
from agentflorence.observability.cost import PriceList

_STT_MODEL = "scribe_v3"
_PROSODY_MODELS = {
    "eleven_multilingual_v2",
    "eleven_flash_v2",
    "eleven_flash_v2_5",
    "eleven_turbo_v2",
    "eleven_turbo_v2_5",
}


def _settings(request: SpeechRequest, model: str) -> ElevenVoiceSettings | None:
    settings: dict[str, float] = {}
    if request.stability is not None:
        settings["stability"] = request.stability
    similarity = request.settings.get("similarity_boost", request.settings.get("similarity"))
    if (
        model not in {"eleven_v3", "eleven_v3_conversational"}
        and isinstance(similarity, int | float)
        and not isinstance(similarity, bool)
    ):
        settings["similarity_boost"] = float(similarity)
    # The v4 variants only apply stability and similarity for ordinary voices.
    if model in _PROSODY_MODELS:
        for name in ("style", "speed"):
            value = request.settings.get(name)
            if isinstance(value, int | float) and not isinstance(value, bool):
                settings[name] = float(value)
    return ElevenVoiceSettings.model_validate(settings) if settings else None


def _timings(alignment: CharacterAlignmentResponseModel) -> list[Word]:
    words: list[Word] = []
    text = ""
    start = end = 0.0
    for char, left, right in zip(
        alignment.characters,
        alignment.character_start_times_seconds,
        alignment.character_end_times_seconds,
        strict=True,
    ):
        if char.isspace():
            if text:
                words.append(Word(text=text, start=start, end=end))
                text = ""
            continue
        if not text:
            start = left
        text += char
        end = right
    if text:
        words.append(Word(text=text, start=start, end=end))
    return words


class _ElevenLabs:
    name = "elevenlabs"

    def __init__(
        self, prices: PriceList, api_key: str, transport: httpx.AsyncBaseTransport | None
    ) -> None:
        self._key = api_key
        self._prices = prices
        self._client = AsyncElevenLabs(
            api_key=api_key, httpx_client=http_client(transport, timeout=240)
        )


class ElevenLabsTTS(_ElevenLabs):
    def __init__(
        self,
        prices: PriceList,
        api_key: str,
        *,
        model: str = "eleven_multilingual_v2",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(prices, api_key, transport)
        self.model = model
        self.price_ref = f"{self.name}/{model}"

    def quote(self, request: SpeechRequest) -> Money:
        self._check_model(request)
        return quote_usage(
            self._prices, self.price_ref, "per_1k_characters", Decimal(len(request.text))
        )

    def _check_model(self, request: SpeechRequest) -> None:
        if request.model is not None and request.model != self.model:
            raise ValueError("speech model must match the ElevenLabs adapter model")

    async def synthesize(self, request: SpeechRequest) -> SpeechAudio:
        self._check_model(request)
        try:
            # PCM at 24 kHz avoids the tier restriction on high-rate WAV.
            language = request.language.split("-", 1)[0]
            result = await self._client.text_to_speech.convert_with_timestamps(
                request.voice_id,
                text=request.text,
                model_id=self.model,
                language_code=OMIT if self.model == "eleven_multilingual_v2" else language,
                voice_settings=_settings(request, self.model) or OMIT,
                output_format="pcm_24000",
                request_options={"max_retries": 0},
            )
            pcm = base64.b64decode(result.audio_base_64, validate=True)
        except ApiError as error:
            reason = vendor_reason(error.body, self._key)
            raise provider_failure(self.name, "synthesis", error.status_code, reason) from None
        except (httpx.RequestError, ParsingError, ValueError, TypeError, AttributeError):
            raise provider_failure(self.name, "synthesis") from None

        alignment = result.alignment or result.normalized_alignment
        characters = len(request.text)
        try:
            wav = await asyncio.to_thread(pcm24k_to_wav, pcm)
            timings = _timings(alignment) if alignment is not None else None
        except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError):
            # The service returned audio, so a local conversion failure can still be billed.
            raise ProviderError(
                "ElevenLabs returned unusable synthesis audio or timings",
                billing="billed",
                usage=[(speech_usage(self.model, characters), self.price_ref)],
            ) from None
        return SpeechAudio(wav=wav, characters=characters, timings=timings)


class ElevenLabsTranscriber(_ElevenLabs):
    price_ref = f"elevenlabs/{_STT_MODEL}"

    def __init__(
        self, prices: PriceList, api_key: str, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        super().__init__(prices, api_key, transport)

    def quote(self, audio_seconds: float) -> Money:
        return quote_usage(
            self._prices, self.price_ref, "per_audio_minute", Decimal(str(audio_seconds))
        )

    async def transcribe(self, audio: bytes, language: str) -> Transcript:
        try:
            result = await self._client.speech_to_text.convert(
                file=("narration.wav", audio, "audio/wav"),
                model_id=_STT_MODEL,
                language_code=language.split("-", 1)[0],
                timestamps_granularity="word",
                request_options={"max_retries": 0},
            )
            if not isinstance(result, SpeechToTextChunkResponseModel):
                raise ValueError("expected a synchronous single transcript")
            words = [
                Word(text=word.text, start=word.start, end=word.end)
                for word in result.words
                if word.type == "word" and word.start is not None and word.end is not None
            ]
            return Transcript(text=result.text, words=words)
        except ApiError as error:
            reason = vendor_reason(error.body, self._key)
            raise provider_failure(self.name, "transcription", error.status_code, reason) from None
        except (httpx.RequestError, ParsingError, ValueError, TypeError, AttributeError):
            raise provider_failure(self.name, "transcription") from None
