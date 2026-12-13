import json
from dataclasses import dataclass, field
from typing import Any

import pytest
from sqlalchemy import select

from agentflorence.audio.base import SpeechAudio, SpeechRequest, Transcript, Word
from agentflorence.audio.fake import FakeTranscriber, FakeTTS, embedded_words
from agentflorence.storage import models
from agentflorence.workflow.worker import publish_readiness
from tests.support.harness import Harness

pytestmark = pytest.mark.integration


class TimedVoice(FakeTTS):
    name = "elevenlabs"
    price_ref = "elevenlabs/eleven_v4"

    async def synthesize(self, request: SpeechRequest) -> SpeechAudio:
        speech = await super().synthesize(request)
        speech.timings = embedded_words(speech.wav)
        return speech


@dataclass
class ListeningVoice(FakeTranscriber):
    name = "elevenlabs"
    price_ref = "elevenlabs/scribe_v3"

    audio: list[bytes] = field(default_factory=list)
    script: str = ""

    async def transcribe(self, audio: bytes, language: str) -> Transcript:
        self.audio.append(audio)
        return Transcript(
            text=self.script,
            words=[
                Word(text=word, start=index * 0.2 + 0.2, end=index * 0.2 + 0.35)
                for index, word in enumerate(self.script.split())
            ],
        )


def test_processed_audio_and_transcript_timings_survive_resume(
    app: Harness,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    services = app.services
    services.settings.provider_mode = "live"
    publish_readiness(
        services.sessions,
        services.registry.digest,
        {"ANTHROPIC_API_KEY": True, "DEEPSEEK_API_KEY": True, "ELEVENLABS_API_KEY": True},
    )
    for provider in ("anthropic", "deepseek"):  # whichever the configured reviewer uses
        services.providers.override(provider, app.llm)
    services.tts["elevenlabs"] = TimedVoice()
    stt = ListeningVoice()
    services.transcribers["elevenlabs"] = stt
    rid = app.start(voice={"provider": "elevenlabs", "voice_id": "test-voice"})
    app.drain()
    app.pick(rid)
    pause = app.open_pause(rid)
    stt.script = " ".join(line["text"] for line in pause["payload"]["plan"]["lines"])
    render = app.renderer.run_job
    failed = False

    def fail_once(manifest: dict[str, Any], deadline_s: float) -> dict[str, Any]:
        nonlocal failed
        if manifest["kind"] == "video" and not failed:
            failed = True
            raise RuntimeError("renderer temporarily unavailable")
        return render(manifest, deadline_s)

    monkeypatch.setattr(app.renderer, "run_job", fail_once)
    app.approve(rid)
    branch = app.branch(rid)
    assert branch["status"] == "failed"
    frozen = branch["narration"]
    assert frozen["provider_timings_discarded"] and frozen["timing_source"] == "transcript"
    app.client.resume(branch["id"])
    app.drain()
    delivered = app.branch(rid)
    assert delivered["status"] == "delivered", delivered["stop_reason"]
    assert delivered["narration"] == frozen
    with services.sessions() as session:
        row = session.scalars(select(models.Narration)).one()
        calls = session.scalars(
            select(models.Call).where(models.Call.kind.in_(("tts", "stt")))
        ).all()
    assert row.status == "frozen"
    assert row.raw_audio_hash != row.audio_hash
    assert stt.audio == [services.artifacts.get(row.audio_hash)]
    assert {call.requested_model for call in calls} == {"eleven_v4", "scribe_v3"}
    assert len(calls) == 2 and len({call.call_key for call in calls}) == 2
    timings = json.loads(services.artifacts.get(row.timings_hash))
    assert timings["source"] == "transcript"
    assert timings["provider_timings_discarded"] is True
    assert timings["words"][0]["start"] == pytest.approx(0.2)
    # Re-enter the finished audio node as if its graph checkpoint were lost after commit.
    from agentflorence.workflow.nodes.narration import narration

    result = narration(
        services,
        {
            "branch_id": row.branch_id,
            "plan_version_id": row.plan_version_id,
            "approval": {"pause_id": row.approval_pause_id},
        },
    )
    assert result["narration_id"] == row.id
    with services.sessions() as session:
        assert len(session.scalars(select(models.Narration)).all()) == 1


def test_long_audio_reopens_approval_without_transcription(app: Harness) -> None:
    rid = app.start()
    app.drain()
    app.pick(rid)
    app.approve(rid, voice={"provider": "fake", "other": {"fake_duration_s": 36}})
    assert app.open_pause(rid)["kind"] == "approval"
    with app.services.sessions() as session:
        assert session.scalars(
            select(models.Call.kind).where(
                models.Call.kind.in_(("stt", "tts")),
            )
        ).all() == ["tts"]
    # Another identical failure still needs a fresh unresolved pause.
    app.approve(rid, voice={"provider": "fake", "other": {"fake_duration_s": 36}})
    assert app.open_pause(rid)["kind"] == "approval"
