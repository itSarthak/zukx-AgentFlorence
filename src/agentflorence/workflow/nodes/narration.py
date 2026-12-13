"""Settle synthesis and transcription separately before freezing approved narration."""

import asyncio
import base64
import json
import subprocess
import wave
from typing import Any

from sqlalchemy import select

from agentflorence.audio.align import align_words
from agentflorence.audio.base import SpeechRequest, Transcript, Word, speech_usage, transcript_usage
from agentflorence.audio.fake import wav_seconds
from agentflorence.audio.process import ProcessedAudio, process_audio
from agentflorence.audio.verify import GateOutcome, check_duration, check_transcript
from agentflorence.core.errors import ProviderError
from agentflorence.core.plan import Plan, canonical_json
from agentflorence.core.run_config import VoiceSettings
from agentflorence.core.voice import VOICES, voice_model
from agentflorence.observability.logging import redact
from agentflorence.observability.paid_call import (
    CallContext,
    Outcome,
    PaidCall,
    bound_timeout,
    current_dispatch,
)
from agentflorence.observability.spans import Span
from agentflorence.storage import models
from agentflorence.storage.queue import lock_branch
from agentflorence.storage.versions import add_narration
from agentflorence.workflow.context import BranchContext, load_branch, version_of
from agentflorence.workflow.services import Services
from agentflorence.workflow.state import RunState


def _voice(branch: BranchContext, state: RunState) -> VoiceSettings:
    chosen = state.get("approval", {}).get("voice")
    return VoiceSettings.model_validate(chosen) if chosen else branch.config.voice


def _call_context(branch: BranchContext, span: Span, input_version: str) -> CallContext:
    return CallContext(
        branch_id=branch.branch_id,
        attempt_id=span.attempt_id,
        step=span.step,
        input_version=input_version,
        correlation_id=span.correlation_id,
    )


def synthesize(
    services: Services, branch: BranchContext, span: Span, voice: VoiceSettings, text: str
) -> dict[str, Any]:
    tts = services.speech_provider(voice)
    # The approval is part of the key: approving again is the user's request for a new take.
    context = _call_context(branch, span, version_of(text, voice.model_dump(), span.step))
    model = voice_model(voice)
    request = SpeechRequest(
        text=text,
        voice_id=voice.voice_id,
        model=voice.model if voice.provider == "fake" else model,
        pace=voice.pace,
        stability=voice.stability,
        settings=voice.other,
        correlation_id=context.correlation_id,
        call_key=context.key(),
    )

    def invoke() -> Outcome:
        dispatched = request.model_copy(update={"call_key": current_dispatch().call_key})
        speech = asyncio.run(asyncio.wait_for(tts.synthesize(dispatched), bound_timeout(600.0)))
        body = {
            "wav": base64.b64encode(speech.wav).decode(),
            "characters": speech.characters,
            "timings": [w.model_dump() for w in speech.timings] if speech.timings else None,
        }
        line = speech_usage(model, speech.characters)
        return Outcome(response=json.dumps(body).encode(), usage=[(line, tts.price_ref)])

    response = services.paid.call(
        PaidCall(
            context=context,
            kind="tts",
            provider=tts.name,
            model=model,
            request=request.model_dump_json(exclude={"correlation_id", "call_key"}).encode(),
            quote=lambda: tts.quote(request),
        ),
        invoke,
    )
    body: dict[str, Any] = json.loads(response)
    return body


def transcribe(
    services: Services, branch: BranchContext, span: Span, voice: VoiceSettings, audio_hash: str
) -> Transcript:
    stt = services.transcription_provider(voice)
    model = VOICES[voice.provider].transcriber
    audio = services.artifacts.get(audio_hash)
    seconds = wav_seconds(audio)
    context = _call_context(branch, span, version_of(audio_hash))

    def invoke() -> Outcome:
        transcript = asyncio.run(
            asyncio.wait_for(stt.transcribe(audio, "en-IN"), bound_timeout(600.0))
        )
        return Outcome(
            response=transcript.model_dump_json().encode(),
            usage=[(transcript_usage(model, seconds), stt.price_ref)],
        )

    response = services.paid.call(
        PaidCall(
            context=context,
            kind="stt",
            provider=stt.name,
            model=model,
            request=audio_hash.encode(),
            quote=lambda: stt.quote(seconds),
        ),
        invoke,
    )
    return Transcript.model_validate_json(response)


def prepare_audio(voice: VoiceSettings, raw: bytes) -> ProcessedAudio:
    # The fake transcriber reads a private WAV chunk that ffmpeg would discard.
    if voice.provider == "fake":
        return ProcessedAudio(raw, silence_changed=False, tempo_changed=False)
    return process_audio(raw)


def _gate_rows(
    attempt_id: str,
    outcomes: list[GateOutcome],
    audio_hash: str,
) -> list[models.GateResult]:
    return [
        models.GateResult(
            attempt_id=attempt_id,
            gate=outcome.gate,
            policy_version="1",
            passed=outcome.passed,
            detail={
                **outcome.detail,
                "problems": [{"message": outcome.reason}] if outcome.reason else [],
            },
            artifact_hash=audio_hash,
        )
        for outcome in outcomes
    ]


def _result(row: models.Narration) -> dict[str, Any]:
    if row.status == "rejected":
        return {"rejection": f"narration rejected: {row.reason}", "narration_id": ""}
    return {"narration_id": row.id, "rejection": ""}


def narration(services: Services, state: RunState) -> dict[str, Any]:
    branch = load_branch(services, state["branch_id"])
    voice = _voice(branch, state)
    pause_id = state["approval"]["pause_id"]
    with services.sessions() as session:
        version = session.get_one(models.PlanVersion, state["plan_version_id"])
        existing = session.scalar(
            select(models.Narration).where(
                models.Narration.approval_pause_id == pause_id,
            )
        )
    if existing is not None:
        # A commit may survive a worker crash before LangGraph checkpoints this node.
        return _result(existing)
    script = Plan.model_validate_json(services.artifacts.get(version.artifact_hash)).script
    with services.spans.attempt(branch.branch_id, "narration") as span:
        keyed = Span(span.attempt_id, span.branch_id, f"narration-{pause_id}", span.correlation_id)
        try:
            speech = synthesize(services, branch, keyed, voice, script)
        except ProviderError as error:
            return {
                "rejection": f"narration synthesis failed: {redact(error.message)}",
                "narration_id": "",
            }
        raw = base64.b64decode(speech["wav"])
        raw_hash = services.artifacts.put(raw, "audio/wav")
        audio_hash = raw_hash
        duration = 0.0
        source = None
        changed = False
        discarded = False
        words: list[Word] = []
        try:
            processed = prepare_audio(voice, raw)
            audio_hash = services.artifacts.put(processed.wav, "audio/wav")
            duration = wav_seconds(processed.wav)
            changed = processed.tempo_changed or processed.silence_changed
            discarded = bool(speech["timings"]) and changed
            outcomes = [check_duration(duration)]
        except (ValueError, wave.Error, EOFError, subprocess.SubprocessError):
            outcomes = [GateOutcome("narration", False, "audio processing failed", {})]

        # Neither a server nor the budget needs a transcription of a take that is too long.
        if outcomes[0].passed:
            try:
                transcript = transcribe(services, branch, keyed, voice, audio_hash)
            except ProviderError as error:
                outcomes.append(GateOutcome("transcript", False, redact(error.message), {}))
            else:
                outcomes.append(check_transcript(script, transcript.text))
                if outcomes[-1].passed:
                    source = "transcript"
                    anchors = transcript.words
                    if speech["timings"] and not discarded:
                        source = "provider"
                        anchors = [Word.model_validate(word) for word in speech["timings"]]
                    if anchors:
                        words = align_words(script, anchors, duration)
                    else:
                        outcomes.append(
                            GateOutcome("transcript", False, "no word timings returned", {})
                        )
        rejection = next((o.reason for o in outcomes if not o.passed), None)
        timings = {
            "duration": duration,
            "words": [w.model_dump() for w in words],
            "source": source,
            "provider_timings_discarded": discarded,
            "time_axis_changed": changed,
        }
        timings_hash = services.artifacts.put(canonical_json(timings), "application/json")
        with services.sessions.begin() as session:
            lock_branch(session, branch.branch_id)
            row = add_narration(
                session,
                branch_id=branch.branch_id,
                approval_pause_id=pause_id,
                plan_version_id=version.id,
                audio_hash=audio_hash,
                raw_audio_hash=raw_hash,
                timings_hash=timings_hash,
                voice={
                    **voice.model_dump(mode="json"),
                    "model": voice_model(voice),
                },
                duration_s=duration,
                status="rejected" if rejection else "frozen",
                reason=rejection,
            )
            session.add_all(_gate_rows(span.attempt_id, outcomes, audio_hash))
    return _result(row)
