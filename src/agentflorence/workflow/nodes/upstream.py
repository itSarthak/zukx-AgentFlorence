"""Steps done once before a run splits: angles, plan, critique and narration."""

import base64
import json
from typing import Any

from agentflorence.agents import angle, critic, planner
from agentflorence.audio.base import (
    SpeechRequest,
    Transcript,
    Word,
    speech_usage,
    transcript_usage,
)
from agentflorence.audio.fake import wav_seconds
from agentflorence.audio.verify import GateOutcome, check_duration, check_transcript
from agentflorence.core.plan import Critique, Plan, canonical_json
from agentflorence.core.run_config import StepName, VoiceSettings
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
from agentflorence.storage.versions import add_narration, add_plan_version
from agentflorence.workflow.context import BranchContext, StepLLM, load_branch, version_of
from agentflorence.workflow.services import Services
from agentflorence.workflow.state import RunState


def _article(services: Services, branch: BranchContext) -> str:
    return services.artifacts.get(branch.article_hash).decode()


def ingest(services: Services, state: RunState) -> dict[str, Any]:
    branch = load_branch(services, state["branch_id"])
    _article(services, branch)  # fails here, before anything is spent, if the bytes are damaged
    return {"article_hash": branch.article_hash}


def angles(services: Services, state: RunState) -> dict[str, Any]:
    branch = load_branch(services, state["branch_id"])
    prompt = services.prompts.load("angle", branch.config.prompts.get(StepName.angle))
    with services.spans.attempt(branch.branch_id, "angles") as span:
        llm = StepLLM(
            services,
            branch,
            span,
            role=StepName.angle,
            input_version=version_of(branch.article_hash, prompt.version),
        )
        result = angle.propose(llm.ask, prompt, _article(services, branch))
        digest = services.artifacts.put(canonical_json(result), "application/json")
    return {"angles_hash": digest}


def plan(services: Services, state: RunState) -> dict[str, Any]:
    branch = load_branch(services, state["branch_id"])
    config = branch.config
    prompt = services.prompts.load("planner", config.prompts.get(StepName.planner))
    instructions = "\n".join(filter(None, [config.script_instructions, config.audio_instructions]))
    with services.spans.attempt(branch.branch_id, "plan") as span:
        llm = StepLLM(
            services,
            branch,
            span,
            role=StepName.planner,
            input_version=version_of(
                branch.article_hash, state["angle"], prompt.version, instructions
            ),
        )
        draft = planner.write_plan(
            llm.ask,
            prompt,
            article=_article(services, branch),
            angle=state["angle"],
            additions=[],
            instructions=instructions,
        )
        digest = services.artifacts.put(canonical_json(draft), "application/json")
    return {"draft_hash": digest}


def critique(services: Services, state: RunState) -> dict[str, Any]:
    branch = load_branch(services, state["branch_id"])
    config = branch.config
    critic_prompt = services.prompts.load("critic", config.prompts.get(StepName.critic))
    planner_prompt = services.prompts.load("planner", config.prompts.get(StepName.planner))
    article = _article(services, branch)
    draft = Plan.model_validate_json(services.artifacts.get(state["draft_hash"]))
    with services.spans.attempt(branch.branch_id, "critique") as span:
        reviewer = StepLLM(
            services,
            branch,
            span,
            role=StepName.critic,
            input_version=version_of(state["draft_hash"], critic_prompt.version),
        )
        findings: Critique = critic.critique(
            reviewer.ask, critic_prompt, article=article, plan=draft
        )
        critique_hash = services.artifacts.put(canonical_json(findings), "application/json")
        writer = StepLLM(
            services,
            branch,
            span,
            role=StepName.planner,
            input_version=version_of(state["draft_hash"], critique_hash, planner_prompt.version),
        )
        # Offset so the revision's keys never collide with the critic's in this attempt.
        writer.operation = 100
        revised = planner.revise(
            writer.ask,
            planner_prompt,
            article=article,
            angle=state["angle"],
            draft=draft,
            critique=findings,
        )
        digest = services.artifacts.put(canonical_json(revised), "application/json")
        with services.sessions.begin() as session:
            lock_branch(session, branch.branch_id)
            version = add_plan_version(session, branch.branch_id, digest, "model")
    return {"plan_version_id": version.id, "critique_hash": critique_hash}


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
    tts = services.tts[voice.provider]
    # The approval is part of the key: approving again is the user's request for a new take.
    context = _call_context(branch, span, version_of(text, voice.model_dump(), span.step))
    request = SpeechRequest(
        text=text,
        voice_id=voice.voice_id,
        model=voice.model,
        pace=voice.pace,
        stability=voice.stability,
        settings=voice.other,
        correlation_id=context.correlation_id,
        call_key=context.key(),
    )

    def invoke() -> Outcome:
        import asyncio

        dispatched = request.model_copy(update={"call_key": current_dispatch().call_key})
        speech = asyncio.run(asyncio.wait_for(tts.synthesize(dispatched), bound_timeout(600.0)))
        body = {
            "wav": base64.b64encode(speech.wav).decode(),
            "characters": speech.characters,
            "timings": [w.model_dump() for w in speech.timings] if speech.timings else None,
        }
        line = speech_usage(voice.model or voice.provider, speech.characters)
        return Outcome(response=json.dumps(body).encode(), usage=[(line, tts.price_ref)])

    response = services.paid.call(
        PaidCall(
            context=context,
            kind="tts",
            provider=tts.name,
            model=voice.model or voice.provider,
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
    stt = services.transcribers[voice.provider]
    audio = services.artifacts.get(audio_hash)
    seconds = wav_seconds(audio)
    context = _call_context(branch, span, version_of(audio_hash))

    def invoke() -> Outcome:
        import asyncio

        transcript = asyncio.run(
            asyncio.wait_for(stt.transcribe(audio, "en-IN"), bound_timeout(600.0))
        )
        return Outcome(
            response=transcript.model_dump_json().encode(),
            usage=[(transcript_usage(voice.provider, seconds), stt.price_ref)],
        )

    response = services.paid.call(
        PaidCall(
            context=context,
            kind="stt",
            provider=stt.name,
            model=voice.provider,
            request=audio_hash.encode(),
            quote=lambda: stt.quote(seconds),
        ),
        invoke,
    )
    return Transcript.model_validate_json(response)


def record_gates(
    services: Services, attempt_id: str, outcomes: list[GateOutcome], artifact_hash: str
) -> None:
    with services.sessions.begin() as session:
        lock_branch(session, session.get_one(models.Attempt, attempt_id).branch_id)
        for outcome in outcomes:
            problems = [{"message": outcome.reason}] if outcome.reason else []
            session.add(
                models.GateResult(
                    attempt_id=attempt_id,
                    gate=outcome.gate,
                    policy_version="1",
                    passed=outcome.passed,
                    detail={**outcome.detail, "problems": problems},
                    artifact_hash=artifact_hash,
                )
            )


def narration(services: Services, state: RunState) -> dict[str, Any]:
    branch = load_branch(services, state["branch_id"])
    voice = _voice(branch, state)
    with services.sessions() as session:
        version = session.get_one(models.PlanVersion, state["plan_version_id"])
    script = Plan.model_validate_json(services.artifacts.get(version.artifact_hash)).script
    step = "narration"
    with services.spans.attempt(branch.branch_id, step) as span:
        # The pause id makes each approval's synthesis a separate call.
        keyed = Span(
            span.attempt_id,
            span.branch_id,
            f"{step}-{state['approval']['pause_id'][:8]}",
            span.correlation_id,
        )
        speech = synthesize(services, branch, keyed, voice, script)
        audio_hash = services.artifacts.put(base64.b64decode(speech["wav"]), "audio/wav")
        duration = wav_seconds(services.artifacts.get(audio_hash))
        outcomes = [check_duration(duration)]
        words: list[Word] = []
        # Duration first: transcription is paid, and a take of the wrong length is rejected anyway.
        if outcomes[0].passed:
            transcript = transcribe(services, branch, keyed, voice, audio_hash)
            words = transcript.words
            outcomes.append(check_transcript(script, transcript.text))
        record_gates(services, span.attempt_id, outcomes, audio_hash)
        rejection = next((o.reason for o in outcomes if not o.passed), "")
        timings = {"duration": duration, "words": [w.model_dump() for w in words]}
        timings_hash = services.artifacts.put(canonical_json(timings), "application/json")
        with services.sessions.begin() as session:
            lock_branch(session, branch.branch_id)
            row = add_narration(
                session,
                branch_id=branch.branch_id,
                plan_version_id=version.id,
                audio_hash=audio_hash,
                raw_audio_hash=audio_hash,
                timings_hash=timings_hash,
                voice=voice.model_dump(mode="json"),
                duration_s=duration,
                status="rejected" if rejection else "frozen",
                reason=rejection or None,
            )
    if rejection:
        return {"rejection": f"narration rejected: {rejection}", "narration_id": ""}
    return {"narration_id": row.id, "rejection": ""}
