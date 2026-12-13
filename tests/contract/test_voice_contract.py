"""Every voice and transcription adapter passes this suite."""

import asyncio
import io
import wave
from collections.abc import Callable

import pytest

from agentflorence.audio.base import SpeechRequest, Transcriber, TTSProvider
from agentflorence.audio.fake import FakeTranscriber, FakeTTS

TEXT = "Your laptop has eight cores. A cloud server shares sixty four."


def fake() -> tuple[TTSProvider, Transcriber]:
    return FakeTTS(), FakeTranscriber()


ADAPTERS: list[Callable[[], tuple[TTSProvider, Transcriber]]] = [fake]


@pytest.fixture(params=ADAPTERS, ids=lambda f: f.__name__)
def voice(request: pytest.FixtureRequest) -> tuple[TTSProvider, Transcriber]:
    made: tuple[TTSProvider, Transcriber] = request.param()
    return made


def request() -> SpeechRequest:
    return SpeechRequest(text=TEXT, voice_id="v", correlation_id="c", call_key="k")


def test_synthesis_returns_wav_and_characters_billed(
    voice: tuple[TTSProvider, Transcriber],
) -> None:
    tts, _ = voice
    assert tts.quote(request()).amount >= 0
    speech = asyncio.run(tts.synthesize(request()))
    with wave.open(io.BytesIO(speech.wav)) as handle:
        assert handle.getnframes() / handle.getframerate() == pytest.approx(25.0, abs=0.01)
    assert speech.characters == len(TEXT)


def test_transcript_words_have_one_shape(voice: tuple[TTSProvider, Transcriber]) -> None:
    tts, stt = voice
    speech = asyncio.run(tts.synthesize(request()))
    assert stt.quote(25.0).amount >= 0
    transcript = asyncio.run(stt.transcribe(speech.wav, "en-IN"))
    assert [w.text for w in transcript.words] == TEXT.split()
    for word in transcript.words:
        assert set(word.model_dump()) == {"text", "start", "end"}
        assert 0 <= word.start < word.end <= 25.0
    starts = [w.start for w in transcript.words]
    assert starts == sorted(starts)


def test_synthesis_is_deterministic(voice: tuple[TTSProvider, Transcriber]) -> None:
    tts, _ = voice
    first = asyncio.run(tts.synthesize(request()))
    assert asyncio.run(tts.synthesize(request())).wav == first.wav
