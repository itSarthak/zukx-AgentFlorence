"""Voice and transcription contract. Both voices give the workflow one word-timing shape."""

from decimal import Decimal
from typing import Protocol

from pydantic import BaseModel, Field

from agentflorence.core.money import Money
from agentflorence.core.usage import UsageLine


class Word(BaseModel):
    text: str
    start: float
    end: float


class SpeechRequest(BaseModel):
    text: str
    language: str = "en-IN"
    voice_id: str = "default"
    model: str | None = None
    pace: float | None = None
    stability: float | None = None
    settings: dict[str, float | str | bool] = Field(default_factory=dict)
    correlation_id: str
    call_key: str


class SpeechAudio(BaseModel):
    wav: bytes
    characters: int
    timings: list[Word] | None = None


class Transcript(BaseModel):
    text: str
    words: list[Word]


class TTSProvider(Protocol):
    name: str
    price_ref: str

    def quote(self, request: SpeechRequest) -> Money: ...

    async def synthesize(self, request: SpeechRequest) -> SpeechAudio: ...


class Transcriber(Protocol):
    name: str
    price_ref: str

    def quote(self, audio_seconds: float) -> Money: ...

    async def transcribe(self, audio: bytes, language: str) -> Transcript: ...


def speech_usage(model: str, characters: int) -> UsageLine:
    return UsageLine(model=model, characters=characters)


def transcript_usage(model: str, seconds: float) -> UsageLine:
    return UsageLine(model=model, audio_seconds=Decimal(f"{seconds:.3f}"))
