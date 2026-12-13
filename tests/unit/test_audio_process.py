import io
import math
import struct
import wave

import pytest


def _tone(*, gap: bool = False) -> bytes:
    rate = 24_000
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        tone = b"".join(
            struct.pack("<h", int(3000 * math.sin(2 * math.pi * 440 * i / rate)))
            for i in range(rate)
        )
        wav.writeframes(tone + (bytes(rate) if gap else b"") + tone)
    return buffer.getvalue()


@pytest.mark.parametrize("gap", [False, True])
def test_reports_removed_silence_without_confusing_resampling_for_trim(gap: bool) -> None:
    from agentflorence.audio.process import process_audio

    result = process_audio(_tone(gap=gap), tempo=1, lead=0, tail=0)
    assert result.silence_changed is gap
    assert not result.tempo_changed
    with wave.open(io.BytesIO(result.wav)) as wav:
        assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (48_000, 2, 2)
        seconds = wav.getnframes() / 48_000
        if gap:
            assert 2 < seconds < 2.45
        else:
            assert seconds == pytest.approx(2, abs=0.001)
        assert len(wav.readframes(wav.getnframes())) == wav.getnframes() * 4


def test_default_tempo_and_padding_invalidate_original_timings() -> None:
    from agentflorence.audio.process import process_audio

    result = process_audio(_tone())
    assert result.tempo_changed
    assert result.silence_changed
    with wave.open(io.BytesIO(result.wav)) as wav:
        assert wav.getnframes() / wav.getframerate() == pytest.approx(2 / 1.15 + 1.3, abs=0.04)
