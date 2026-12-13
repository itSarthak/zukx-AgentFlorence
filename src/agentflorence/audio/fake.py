"""A fixed 25 second voice: tones per word, with the script embedded so it can be "heard" back."""

import io
import json
import math
import struct
import wave
from array import array
from decimal import Decimal

from agentflorence.audio.base import SpeechAudio, SpeechRequest, Transcript, Word
from agentflorence.core.money import Money

RATE = 48_000
DURATION_S = 25.0
CHUNK = b"AFtx"


def _words(text: str, duration: float) -> list[Word]:
    tokens = text.split()
    lead, tail = 0.1, 0.4
    weights = [len(t) + 2 for t in tokens]
    scale = (duration - lead - tail) / max(sum(weights), 1)
    words, at = [], lead
    for token, weight in zip(tokens, weights, strict=True):
        words.append(Word(text=token, start=round(at, 3), end=round(at + weight * scale * 0.85, 3)))
        at += weight * scale
    return words


def _wav(words: list[Word], duration: float) -> bytes:
    frames = int(duration * RATE)
    # Peak 0.3 puts a mono tone near -14 LUFS; the gaps stay audible so loudness gating is stable.
    levels = array("d", [0.22]) * frames
    for word in words:
        start, end = int(word.start * RATE), min(int(word.end * RATE), frames)
        levels[start:end] = array("d", [0.3]) * (end - start)
    step = 2 * math.pi * 440 / RATE
    samples = array("h", (int(32767 * levels[i] * math.sin(step * i)) for i in range(frames)))
    data = samples.tobytes()
    note = json.dumps([w.model_dump() for w in words]).encode()
    note += b" " * (len(note) % 2)
    body = (
        b"WAVE"
        + b"fmt "
        + struct.pack("<IHHIIHH", 16, 1, 1, RATE, RATE * 2, 2, 16)
        + CHUNK
        + struct.pack("<I", len(note))
        + note
        + b"data"
        + struct.pack("<I", len(data))
        + data
    )
    return b"RIFF" + struct.pack("<I", len(body)) + body


def embedded_words(audio: bytes) -> list[Word]:
    at = audio.find(CHUNK)
    if at < 0:
        return []
    size = struct.unpack("<I", audio[at + 4 : at + 8])[0]
    return [Word.model_validate(w) for w in json.loads(audio[at + 8 : at + 8 + size])]


def wav_seconds(audio: bytes) -> float:
    with wave.open(io.BytesIO(audio)) as handle:
        return float(handle.getnframes() / handle.getframerate())


class FakeTTS:
    name = "fake"
    price_ref = "fake/tts"

    def quote(self, request: SpeechRequest) -> Money:
        return Money(Decimal(len(request.text)) * Decimal("0.01") / 1000)

    async def synthesize(self, request: SpeechRequest) -> SpeechAudio:
        duration = float(request.settings.get("fake_duration_s", DURATION_S))
        words = _words(request.text, duration)
        return SpeechAudio(wav=_wav(words, duration), characters=len(request.text))


class FakeTranscriber:
    name = "fake"
    price_ref = "fake/stt"

    def quote(self, audio_seconds: float) -> Money:
        return Money(Decimal(f"{audio_seconds:.3f}") * Decimal("0.01") / 60)

    async def transcribe(self, audio: bytes, language: str) -> Transcript:
        words = embedded_words(audio)
        return Transcript(text=" ".join(w.text for w in words), words=words)
