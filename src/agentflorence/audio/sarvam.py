"""Sarvam Bulbul synthesis and Saaras word transcription."""

import base64
import io
import wave
from array import array
from decimal import Decimal

import httpx
from sarvamai import AsyncSarvamAI
from sarvamai.core.api_error import ApiError

from agentflorence.audio._provider import http_client, provider_failure, quote_usage
from agentflorence.audio.base import SpeechAudio, SpeechRequest, Transcript, Word
from agentflorence.core.errors import vendor_reason
from agentflorence.core.money import Money
from agentflorence.observability.cost import PriceList

_STT_MODEL = "saaras:v4"
_MAX_STT_SECONDS = 30
_SPEAKERS = {"bulbul:v4-flash": "shubh_en_narration", "bulbul:v3": "shubh"}


class _Sarvam:
    name = "sarvam"

    def __init__(
        self, prices: PriceList, api_key: str, transport: httpx.AsyncBaseTransport | None
    ) -> None:
        self._key = api_key
        self._prices = prices
        self._client = AsyncSarvamAI(
            api_subscription_key=api_key,
            httpx_client=http_client(transport, timeout=60),
            logging={"silent": True},
        )


def _pieces(audio: bytes) -> list[tuple[float, bytes]]:
    """Audio the instant endpoint accepts, each piece with the second it starts at.

    Longer audio is cut once, at the quietest moment that leaves both halves short enough.
    """
    try:
        with wave.open(io.BytesIO(audio)) as source:
            params = source.getparams()
            frames = source.readframes(params.nframes)
    except (wave.Error, EOFError):
        return [(0.0, audio)]
    limit = _MAX_STT_SECONDS * params.framerate
    width = params.sampwidth * params.nchannels
    total = len(frames) // width
    if total <= limit or params.sampwidth != 2:
        return [(0.0, audio)]
    window = params.framerate // 50
    samples = array("h", frames)

    def loudness(start: int) -> tuple[int, int]:
        span = samples[start * params.nchannels : (start + window) * params.nchannels]
        return sum(map(abs, span)), abs(start + window // 2 - total // 2)

    lowest, highest = max(total - limit, 0), min(limit, total) - window
    cut = min(range(lowest, highest + 1, window), key=loudness) + window // 2
    pieces = []
    for start, end in ((0, cut), (cut, total)):
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as piece:
            piece.setparams(params)
            piece.writeframes(frames[start * width : end * width])
        pieces.append((start / params.framerate, buffer.getvalue()))
    return pieces


class SarvamTTS(_Sarvam):
    def __init__(
        self,
        prices: PriceList,
        api_key: str,
        *,
        model: str = "bulbul:v4-flash",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if model not in _SPEAKERS:
            raise ValueError("unsupported Sarvam synthesis model")
        super().__init__(prices, api_key, transport)
        # The journal reads price_ref from the adapter, so bind it to the dispatched model.
        self.model = model
        self.price_ref = f"{self.name}/{model}"

    def _check_request(self, request: SpeechRequest) -> None:
        if request.model is not None and request.model != self.model:
            raise ValueError("speech model must match the Sarvam adapter model")
        if request.pace is not None and not 0.5 <= request.pace <= 2:
            raise ValueError("Sarvam pace must be between 0.5 and 2")

    def quote(self, request: SpeechRequest) -> Money:
        self._check_request(request)
        return quote_usage(
            self._prices, self.price_ref, "per_1k_characters", Decimal(len(request.text))
        )

    async def synthesize(self, request: SpeechRequest) -> SpeechAudio:
        self._check_request(request)
        try:
            result = await self._client.text_to_speech.convert(
                text=request.text,
                language_code=request.language,
                model=self.model,
                speaker=_SPEAKERS[self.model]
                if request.voice_id == "default"
                else request.voice_id,
                pace=1.0 if request.pace is None else request.pace,
                output_audio_codec="wav",
                request_options={"max_retries": 0},
            )
            wav = base64.b64decode(result.audios[0], validate=True)
            with wave.open(io.BytesIO(wav)) as audio:
                if not audio.getnframes():
                    raise ValueError("empty audio")
        except ApiError as error:
            reason = vendor_reason(error.body, self._key)
            raise provider_failure(self.name, "synthesis", error.status_code, reason) from None
        except (
            httpx.RequestError,
            ValueError,
            IndexError,
            TypeError,
            AttributeError,
            wave.Error,
            EOFError,
        ):
            raise provider_failure(self.name, "synthesis") from None
        return SpeechAudio(wav=wav, characters=len(request.text))


class SarvamTranscriber(_Sarvam):
    price_ref = f"sarvam/{_STT_MODEL}"

    def __init__(
        self, prices: PriceList, api_key: str, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        super().__init__(prices, api_key, transport)

    def quote(self, audio_seconds: float) -> Money:
        return quote_usage(
            self._prices, self.price_ref, "per_audio_minute", Decimal(str(audio_seconds))
        )

    async def transcribe(self, audio: bytes, language: str) -> Transcript:
        texts: list[str] = []
        words: list[Word] = []
        for offset, piece in _pieces(audio):
            heard = await self._transcribe(piece, language)
            texts.append(heard.text)
            words += [
                Word(text=word.text, start=word.start + offset, end=word.end + offset)
                for word in heard.words
            ]
        return Transcript(text=" ".join(texts), words=words)

    async def _transcribe(self, audio: bytes, language: str) -> Transcript:
        try:
            result = await self._client.speech_to_text.transcribe(
                file=("narration.wav", audio, "audio/wav"),
                model=_STT_MODEL,
                mode="verbatim",
                language_code=language,
                timestamp_granularity="word",
                request_options={"max_retries": 0},
            )
            if result.words is None:
                raise ValueError("missing Sarvam word timestamps")
            # A null boundary means the provider heard the word but could not time it.
            words = [
                Word(text=word.text, start=word.start, end=word.end)
                for word in result.words
                if word.start is not None and word.end is not None
            ]
            return Transcript(text=result.transcript, words=words)
        except ApiError as error:
            reason = vendor_reason(error.body, self._key)
            raise provider_failure(self.name, "transcription", error.status_code, reason) from None
        except (httpx.RequestError, ValueError, TypeError, AttributeError):
            raise provider_failure(self.name, "transcription") from None
