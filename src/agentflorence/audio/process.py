"""Deterministic ffmpeg processing for narration audio."""

import json
import re
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

_TARGET = "loudnorm=I=-14:TP=-1.5:LRA=11"
_TRIM = "silenceremove=stop_periods=-1:stop_duration=0.2:stop_threshold=-45dB:stop_silence=0.16"


@dataclass(frozen=True)
class ProcessedAudio:
    wav: bytes
    silence_changed: bool
    tempo_changed: bool


def _ffmpeg(audio: bytes, args: list[str]) -> bytes:
    result = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", *args],
        input=audio,
        capture_output=True,
        check=True,
        timeout=60,
    )
    return result.stderr


def _render_wav(audio: bytes, input_args: list[str], output_args: list[str]) -> tuple[bytes, bytes]:
    # WAV headers need a seekable output so consumers can read the real frame count.
    with TemporaryDirectory() as directory:
        path = Path(directory) / "audio.wav"
        log = _ffmpeg(
            audio, [*input_args, "-i", "pipe:0", *output_args, "-c:a", "pcm_s16le", str(path)]
        )
        return path.read_bytes(), log


def pcm24k_to_wav(audio: bytes) -> bytes:
    if not audio or len(audio) % 2:
        raise ValueError("expected 16-bit PCM samples")
    wav, _ = _render_wav(audio, ["-f", "s16le", "-ar", "24000", "-ac", "1"], [])
    return wav


def _measurement(log: bytes) -> str:
    # loudnorm prints the first-pass measurements to stderr alongside other diagnostics.
    match = re.search(rb'\{\s*"input_i".*?\}', log, re.DOTALL)
    if match is None:
        raise ValueError("ffmpeg did not report loudness measurements")
    measured = json.loads(match[0])
    fields = {"I": "i", "TP": "tp", "LRA": "lra", "thresh": "thresh"}
    inputs = {f"measured_{field}": float(measured[f"input_{key}"]) for field, key in fields.items()}
    inputs["offset"] = float(measured["target_offset"])
    if not all(map(isfinite, inputs.values())):
        raise ValueError("audio has no measurable loudness")
    return ":".join(f"{key}={value}" for key, value in inputs.items())


def _duration(log: bytes, label: bytes) -> Fraction:
    # Filter negotiation can change the sample rate before loudnorm, so compare time.
    pattern = rb"\[ashowinfo@" + label + rb" [^\n]+rate:(\d+) nb_samples:(\d+)"
    frames = re.findall(pattern, log)
    return sum((Fraction(int(count), int(rate)) for rate, count in frames), Fraction())


def process_audio(
    audio: bytes, *, tempo: float = 1.15, lead: float = 0.1, tail: float = 1.2
) -> ProcessedAudio:
    """Apply the reference narration filters and report changes to the time axis."""
    if not 0.5 <= tempo <= 2 or any(not isfinite(v) or v < 0 for v in (lead, tail)):
        raise ValueError("expected tempo in [0.5, 2] and finite, non-negative padding")
    measure = _ffmpeg(
        audio,
        ["-f", "wav", "-i", "pipe:0", "-af", f"{_TARGET}:print_format=json", "-f", "null", "-"],
    )
    filters = ["ashowinfo@before", _TRIM, "ashowinfo@after"]
    if tempo != 1:
        filters.append(f"atempo={tempo}")
    lead_ms = round(lead * 1000)
    filters += [
        f"{_TARGET}:{_measurement(measure)}:linear=true",
        f"adelay={lead_ms}:all=1",
        f"apad=pad_dur={tail:.9f}",
    ]
    wav, log = _render_wav(
        audio, ["-f", "wav"], ["-af", ",".join(filters), "-ar", "48000", "-ac", "2"]
    )
    trimmed = _duration(log, b"before") - _duration(log, b"after") > Fraction(1, 48_000)
    return ProcessedAudio(wav, trimmed or lead_ms > 0 or tail > 0, tempo != 1)
