"""Scene, review, render and delivery for one branch."""

import json
import math
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agentflorence.agents import reviewer
from agentflorence.agents.prompts import data_block
from agentflorence.agents.reviewer import Note
from agentflorence.agents.scene_writer import (
    ACTION_SCHEMA,
    TOOLS,
    Checked,
    Scene,
    SceneRejectedError,
    write_scene,
)
from agentflorence.agents.theme_context import checklist, writer_context
from agentflorence.core.errors import AgentFlorenceError
from agentflorence.core.money import Money
from agentflorence.core.numbers import numbers_in
from agentflorence.core.plan import Plan, canonical_json
from agentflorence.core.run_config import StepName
from agentflorence.core.themes import list_themes
from agentflorence.core.usage import UsageLine
from agentflorence.observability.paid_call import CallContext, Outcome, PaidCall, bound_timeout
from agentflorence.observability.spans import Span
from agentflorence.providers.base import (
    GenerationResult,
    Message,
    TextPart,
    ToolCall,
    ToolResultPart,
)
from agentflorence.storage import models
from agentflorence.storage.queue import lock_branch
from agentflorence.storage.versions import frozen_narration
from agentflorence.workflow.context import BranchContext, StepLLM, load_branch, version_of
from agentflorence.workflow.services import Services
from agentflorence.workflow.state import RunState

FPS = 30
RENDER_DEADLINE_S = 600.0


def narration_of(services: Services, branch: BranchContext) -> models.Narration:
    with services.sessions() as session:
        row = frozen_narration(session, branch.experiment_id, branch.branch_id)
    if row is None:
        raise AgentFlorenceError("there is no frozen narration to render")
    return row


def render_job(
    services: Services,
    branch: BranchContext,
    span: Span,
    manifest: dict[str, Any],
    inputs: list[str],
    *,
    turn: int = 0,
    operation: int = 0,
) -> dict[str, Any]:
    """Run one renderer job, journaled. Outputs are copied into the artifact store."""
    context = CallContext(
        branch_id=branch.branch_id,
        attempt_id=span.attempt_id,
        step=span.step,
        input_version=version_of(manifest),
        turn=turn,
        operation=operation,
        correlation_id=span.correlation_id,
    )

    def invoke() -> Outcome:
        for digest in inputs:
            services.renderer.upload(services.artifacts.get(digest))
        job = services.renderer.run_job(manifest, bound_timeout(RENDER_DEADLINE_S))
        outputs: dict[str, Any] = {}
        produced = job.get("artifacts", {})
        if "video" in produced:
            outputs["video"] = services.artifacts.put(
                services.renderer.fetch(produced["video"]), "video/mp4"
            )
        if "stills" in produced:
            outputs["stills"] = [
                services.artifacts.put(services.renderer.fetch(d), "image/png")
                for d in produced["stills"]
            ]
        result = {
            "status": job["status"],
            "artifacts": outputs,
            "report": job.get("report") or {"passed": False, "gates": []},
            "errors": job.get("errors", []),
            "engine_digest": job.get("engine_digest"),
            "timings": job.get("timings", {}),
        }
        return Outcome(
            response=json.dumps(result).encode(),
            usage=[(UsageLine(model="renderer"), None)],
        )

    response = services.paid.call(
        PaidCall(
            context=context,
            kind="render",
            provider="renderer",
            model="renderer",
            request=json.dumps(manifest).encode(),
            quote=Money(Decimal(0)),
            repeatable=True,
        ),
        invoke,
    )
    result: dict[str, Any] = json.loads(response)
    return result


def _record_gates(
    services: Services,
    attempt_id: str,
    report: dict[str, Any],
    artifact_hash: str,
    stills: list[str],
) -> None:
    with services.sessions.begin() as session:
        lock_branch(session, session.get_one(models.Attempt, attempt_id).branch_id)
        for gate in report.get("gates", []):
            detail = dict(gate.get("detail", {}))
            if stills and gate["gate"] == "layout" and not gate["passed"]:
                detail["frame_artifact"] = stills[0]
            session.add(
                models.GateResult(
                    attempt_id=attempt_id,
                    gate=gate["gate"],
                    policy_version=str(report.get("policy_version", "1")),
                    passed=gate["passed"],
                    detail=detail,
                    artifact_hash=artifact_hash,
                )
            )


def _problems(report: dict[str, Any], errors: list[str]) -> list[str]:
    found = [
        f"{gate['gate']}: {problem.get('message', problem)}"
        + (f" (line {problem['line']} of {problem['file']})" if problem.get("file") else "")
        + (f" (frame {problem['frame']})" if "frame" in problem else "")
        for gate in report.get("gates", [])
        if not gate["passed"]
        for problem in gate.get("detail", {}).get("problems", [])
    ]
    return found or errors


class RendererTools:
    """The writer's tools. Every job is journaled and every verdict stored."""

    def __init__(
        self,
        services: Services,
        branch: BranchContext,
        span: Span,
        narration: models.Narration,
        allowed_numbers: list[str],
        offset: int,
    ) -> None:
        self.services = services
        self.branch = branch
        self.span = span
        self.narration = narration
        self.allowed_numbers = allowed_numbers
        self.offset = offset
        self.operation = 0
        self.tool_calls = 0

    def record(self, call: ToolCall, result: ToolResultPart, turn: int, elapsed_ms: int) -> None:
        request = canonical_json({"tool": call.name, "input": call.input})
        self.tool_calls += 1
        context = CallContext(
            branch_id=self.branch.branch_id,
            attempt_id=self.span.attempt_id,
            step=self.span.step,
            input_version=version_of(request.decode()),
            turn=self.offset + turn,
            operation=self.tool_calls,
            correlation_id=self.span.correlation_id,
        )
        self.services.paid.call(
            PaidCall(
                context=context,
                kind="tool",
                provider="local",
                model=call.name,
                request=request,
                quote=Money(Decimal(0)),
                repeatable=True,
            ),
            lambda: Outcome(
                response=canonical_json({"content": result.content, "is_error": result.is_error}),
                usage=[(UsageLine(model="local"), None)],
                latency_ms=elapsed_ms,
            ),
        )

    def manifest(self, kind: str, scene: Scene) -> tuple[dict[str, Any], list[str], str]:
        hashes = {
            name: self.services.artifacts.put(source.encode(), "text/javascript")
            for name, source in scene.files.items()
        }
        duration = float(self.narration.duration_s)
        manifest = {
            "kind": kind,
            "scene": hashes,
            "cues": scene.cues,
            "timings": self.narration.timings_hash,
            "theme": self.branch.config.theme,
            "fps": FPS,
            "frames": math.ceil(duration * FPS),
            "allowed_numbers": self.allowed_numbers,
        }
        # Cue order is meaningful, so the stored bundle keeps the writer's order.
        bundle = json.dumps({"files": scene.files, "cues": scene.cues}).encode()
        scene_hash = self.services.artifacts.put(bundle, "text/plain")
        return manifest, [self.narration.timings_hash, *hashes.values()], scene_hash

    def _job(self, manifest: dict[str, Any], inputs: list[str], turn: int) -> dict[str, Any]:
        self.operation += 1
        return render_job(
            self.services,
            self.branch,
            self.span,
            manifest,
            inputs,
            turn=self.offset + turn,
            operation=self.operation,
        )

    def check(self, scene: Scene, turn: int) -> Checked:
        manifest, inputs, scene_hash = self.manifest("check", scene)
        result = self._job(manifest, inputs, turn)
        stills = result["artifacts"].get("stills", [])
        report = result["report"]
        _record_gates(self.services, self.span.attempt_id, report, scene_hash, stills)
        passed = result["status"] == "done" and report["passed"]
        failing_frame = next(
            (
                problem["frame"]
                for gate in report.get("gates", [])
                if gate["gate"] == "layout" and not gate["passed"]
                for problem in gate.get("detail", {}).get("problems", [])
                if "frame" in problem
            ),
            0,
        )
        return Checked(
            passed=passed,
            problems=[] if passed else _problems(report, result["errors"]),
            frame=self.services.artifacts.get(stills[0]) if stills else None,
            frame_time=failing_frame / FPS,
        )

    def stills(self, scene: Scene, times: list[float], turn: int) -> list[bytes]:
        manifest, inputs, _ = self.manifest("stills", scene)
        result = self._job({**manifest, "stills": times}, inputs, turn)
        return [self.services.artifacts.get(d) for d in result["artifacts"].get("stills", [])]


@dataclass(frozen=True)
class Material:
    """The frozen inputs every writer and reviewer call for this branch works from."""

    narration: models.Narration
    plan: Plan
    words: str
    numbers: list[str]
    theme: str


def material(services: Services, branch: BranchContext) -> Material:
    narration = narration_of(services, branch)
    with services.sessions() as session:
        version = session.get_one(models.PlanVersion, narration.plan_version_id)
    plan = Plan.model_validate_json(services.artifacts.get(version.artifact_hash))
    timings = json.loads(services.artifacts.get(narration.timings_hash))
    words = "\n".join(
        f"{i}: {w['text']} ({w['start']:.2f} s)" for i, w in enumerate(timings["words"])
    )
    spoken = " ".join(
        " ".join([line.text, line.readout, line.diagram_change, line.appears])
        for line in plan.lines
    )
    return Material(
        narration=narration,
        plan=plan,
        words=words,
        numbers=sorted(set(numbers_in(spoken))),
        theme=writer_context(Path(services.settings.themes_dir), branch.config.theme),
    )


def _write(
    services: Services,
    branch: BranchContext,
    span: Span,
    source: Material,
    opening: str,
    *,
    key: str,
    retries: int,
    offset: int,
) -> Scene:
    prompt = branch.prompt(services.prompts, StepName.scene_writer)
    llm = StepLLM(
        services, branch, span, role=StepName.scene_writer, input_version=version_of(key, opening)
    )
    tools = RendererTools(services, branch, span, source.narration, source.numbers, offset)
    caps = services.registry.entry(branch.model).capabilities
    system = prompt.system
    if not caps.native_tools:
        schema = canonical_json(ACTION_SCHEMA).decode()
        system += f"\nReturn one JSON action matching this schema.\n{schema}"
    if not caps.image_input:
        system += "\nUse written diagnostics to fix visual issues."

    diagnostic_count = 0

    def diagnose(frames: list[tuple[float, bytes]], turn: int) -> str:
        if not frames:
            return "The renderer returned no frames."
        nonlocal diagnostic_count
        diagnostic_count += 1
        fixed = services.registry.reviewer_for(services.settings.provider_mode)
        vision = StepLLM(
            services,
            branch,
            span,
            role=StepName.reviewer,
            model=fixed,
            input_version=version_of(key, opening, "written-diagnostics", diagnostic_count),
        )
        review_prompt = branch.prompt(services.prompts, StepName.reviewer)
        notes = reviewer.review(
            vision.generate,
            review_prompt,
            plan=source.plan,
            checklist=checklist(Path(services.settings.themes_dir), branch.config.theme),
            frames=frames,
            turn=turn,
        )
        return reviewer.diagnostics(notes) or "The reviewer found no visual issues."

    def turn_of(history: list[Message], turn: int) -> GenerationResult:
        llm.operation = 0
        return llm.generate(
            system,
            history,
            schema=None if caps.native_tools else ACTION_SCHEMA,
            tools=TOOLS if caps.native_tools else None,
            turn=turn,
        )

    return write_scene(
        turn_of,
        tools,
        Message(role="user", content=[TextPart(text=opening)]),
        retries=retries,
        max_turns=branch.config.limits.max_turns,
        images=caps.image_input,
        native_tools=caps.native_tools,
        diagnose=None if caps.image_input else diagnose,
    )


def _store_scene(services: Services, scene: Scene) -> str:
    bundle = json.dumps({"files": scene.files, "cues": scene.cues}).encode()
    return services.artifacts.put(bundle, "text/plain")


def _load_scene(services: Services, digest: str) -> Scene:
    bundle = json.loads(services.artifacts.get(digest))
    return Scene(bundle["files"], bundle["cues"])


def scene(services: Services, state: RunState) -> dict[str, Any]:
    branch = load_branch(services, state["branch_id"])
    source = material(services, branch)
    prompt = branch.prompt(services.prompts, StepName.scene_writer)
    opening = prompt.user(
        duration=f"{float(source.narration.duration_s):.1f}",
        words=source.words,
        plan=data_block("plan", canonical_json(source.plan).decode()),
        theme=source.theme,
    )
    limit = branch.config.limits.gate_retries
    with services.spans.attempt(branch.branch_id, "scene") as span:
        caps = services.registry.entry(branch.model).capabilities
        with services.sessions.begin() as session:
            row = lock_branch(session, branch.branch_id)
            row.assistance = {
                **row.assistance,
                "reviewer_assisted": not caps.image_input,
                "json_actions": not caps.native_tools,
            }
        # The retries, then one fresh attempt with a clean history, then failure (FR-015).
        for number, retries in ((1, limit), (2, 0)):
            try:
                written = _write(
                    services,
                    branch,
                    span,
                    source,
                    opening,
                    key=f"attempt-{number}",
                    retries=retries,
                    offset=number * 1000,
                )
                return {"scene_hash": _store_scene(services, written)}
            except SceneRejectedError as error:
                reason = error.message
        raise AgentFlorenceError(
            f"gates still failing after {limit} retries and one fresh attempt: {reason}"
        )


def _review_times(duration: float, cues: dict[str, dict[str, float]]) -> list[float]:
    spread = [round(duration * (i + 0.5) / 6, 2) for i in range(6)]
    return spread[: max(0, 6 - min(len(cues), 2))] + [round(duration - 0.1, 2)] * bool(cues)


def _save_findings(
    services: Services, branch_id: str, attempt_id: str, number: int, notes: list[Note]
) -> None:
    with services.sessions.begin() as session:
        lock_branch(session, branch_id)
        # A replay after a restart must not list the same round twice.
        earlier = (
            select(models.ReviewFinding.id)
            .join(models.Attempt, models.Attempt.id == models.ReviewFinding.attempt_id)
            .where(models.Attempt.branch_id == branch_id, models.ReviewFinding.round == number)
        )
        session.execute(delete(models.ReviewFinding).where(models.ReviewFinding.id.in_(earlier)))
        for note in notes:
            session.add(
                models.ReviewFinding(
                    attempt_id=attempt_id,
                    round=number,
                    severity=note.severity,
                    text=note.text,
                    frame=note.frame,
                )
            )


def review(services: Services, state: RunState) -> dict[str, Any]:
    branch = load_branch(services, state["branch_id"])
    source = material(services, branch)
    prompt = branch.prompt(services.prompts, StepName.reviewer)
    writer = branch.prompt(services.prompts, StepName.scene_writer)
    checklist_text = checklist(Path(services.settings.themes_dir), branch.config.theme)
    rounds = branch.config.limits.review_rounds
    current = _load_scene(services, state["scene_hash"])
    scene_hash = state["scene_hash"]
    with services.spans.attempt(branch.branch_id, "review") as span:
        for number in range(1, rounds + 2):
            tools = RendererTools(
                services, branch, span, source.narration, source.numbers, number * 100
            )
            times = _review_times(float(source.narration.duration_s), current.cues)
            frames = list(zip(times, tools.stills(current, times, 0), strict=False))
            llm = StepLLM(
                services,
                branch,
                span,
                role=StepName.reviewer,
                model=services.registry.reviewer_for(services.settings.provider_mode),
                input_version=version_of(scene_hash, number),
            )
            notes = reviewer.review(
                llm.generate, prompt, plan=source.plan, checklist=checklist_text, frames=frames
            )
            _save_findings(services, branch.branch_id, span.attempt_id, number, notes)
            if not notes or number > rounds:
                break
            opening = writer.user(
                "fix",
                duration=f"{float(source.narration.duration_s):.1f}",
                words=source.words,
                plan=data_block("plan", canonical_json(source.plan).decode()),
                findings=data_block("findings", reviewer.diagnostics(notes)),
                files=data_block(
                    "files",
                    "\n\n".join(f"// {name}\n{code}" for name, code in current.files.items()),
                ),
                theme=source.theme,
            )
            try:
                current = _write(
                    services,
                    branch,
                    span,
                    source,
                    opening,
                    key=f"fix-{number}",
                    retries=branch.config.limits.gate_retries,
                    offset=5000 + number * 1000,
                )
            except SceneRejectedError:
                break  # keep the last scene that passed; the findings stay open
            scene_hash = _store_scene(services, current)
            with services.sessions.begin() as session:
                lock_branch(session, branch.branch_id)
                for row in session.scalars(
                    select(models.ReviewFinding).where(
                        models.ReviewFinding.attempt_id == span.attempt_id,
                        models.ReviewFinding.round == number,
                    )
                ):
                    row.resolved = True
    return {"scene_hash": scene_hash}


def render(services: Services, state: RunState) -> dict[str, Any]:
    branch = load_branch(services, state["branch_id"])
    source = material(services, branch)
    current = _load_scene(services, state["scene_hash"])
    with services.spans.attempt(branch.branch_id, "render") as span:
        tools = RendererTools(services, branch, span, source.narration, source.numbers, 0)
        manifest, inputs, scene_hash = tools.manifest("video", current)
        manifest["audio"] = source.narration.audio_hash
        result = render_job(
            services, branch, span, manifest, [*inputs, source.narration.audio_hash]
        )
        report = result["report"]
        _record_gates(services, span.attempt_id, report, scene_hash, [])
        if result["status"] != "done" or not report["passed"] or "video" not in result["artifacts"]:
            reasons = "; ".join(_problems(report, result["errors"]))[:800]
            raise AgentFlorenceError(f"the video was not delivered: {reasons}")
    return {
        "video_hash": result["artifacts"]["video"],
        "engine_digest": result["engine_digest"] or "",
    }


def _forked_from(session: Session, branch_id: str) -> dict[str, Any]:
    """A video made by a re-run says where its earlier work came from."""
    origin = session.get_one(models.Branch, branch_id).fork
    if not origin:
        return {}
    return {"forked_from": {"branch_id": origin["branch_id"], "step": origin["step"]}}


def deliver(services: Services, state: RunState) -> dict[str, Any]:
    branch = load_branch(services, state["branch_id"])
    narration = narration_of(services, branch)
    with services.sessions.begin() as session:
        lock_branch(session, branch.branch_id)
        experiment = session.get_one(models.Experiment, branch.experiment_id)
        existing = session.scalar(
            select(models.Video).where(models.Video.branch_id == branch.branch_id)
        )
        if existing is None:
            session.add(
                models.Video(
                    branch_id=branch.branch_id,
                    artifact_hash=state["video_hash"],
                    narration_id=narration.id,
                    provenance={
                        **experiment.provenance,
                        "model": branch.model,
                        "engine_digest": state.get("engine_digest", ""),
                        # Another branch of this run may have chosen a different theme since.
                        "theme": branch.config.theme,
                        "theme_version": list_themes(Path(services.settings.themes_dir))[
                            branch.config.theme
                        ],
                        **_forked_from(session, branch.branch_id),
                    },
                )
            )
    return {}
