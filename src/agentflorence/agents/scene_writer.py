"""The writer loop: submit, check, look, fix. The workflow's checks decide, never the writer."""

import base64
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from agentflorence.core.errors import AgentFlorenceError
from agentflorence.providers.base import (
    GenerationResult,
    ImagePart,
    Message,
    TextPart,
    ToolCall,
    ToolResultPart,
    ToolSpec,
)

_FILE_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*\.jsx")
MAX_FILES = 6
MAX_BYTES = 200 * 1024
MAX_STILLS = 6

TOOLS = [
    ToolSpec(
        name="submit_scene",
        description="Replace the scene folder with these files and cues.",
        input_schema={
            "type": "object",
            "properties": {
                "files": {"type": "object", "additionalProperties": {"type": "string"}},
                "cues": {
                    "type": "object",
                    "additionalProperties": {
                        "type": "object",
                        "properties": {"word": {"type": "integer"}, "lead": {"type": "number"}},
                        "required": ["word"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["files", "cues"],
            "additionalProperties": False,
        },
    ),
    ToolSpec(
        name="run_checks",
        description="Run every automated gate on the submitted scene.",
        input_schema={"type": "object", "properties": {}, "additionalProperties": False},
    ),
    ToolSpec(
        name="render_stills",
        description="Render frames of the submitted scene at these times in seconds.",
        input_schema={
            "type": "object",
            "properties": {"times": {"type": "array", "items": {"type": "number"}}},
            "required": ["times"],
            "additionalProperties": False,
        },
    ),
]


@dataclass(frozen=True)
class Scene:
    files: dict[str, str]
    cues: dict[str, dict[str, float]]


@dataclass(frozen=True)
class Checked:
    passed: bool
    problems: list[str] = field(default_factory=list)
    frame: bytes | None = None


class SceneTools(Protocol):
    def check(self, scene: Scene, turn: int) -> Checked: ...

    def stills(self, scene: Scene, times: list[float], turn: int) -> list[bytes]: ...

    def record(self, call: ToolCall, result: ToolResultPart, turn: int, elapsed_ms: int) -> None:
        """Every tool call the writer makes is journaled (FR-032)."""


class SceneRejectedError(AgentFlorenceError):
    """This attempt is over: the retries or turns are used up."""

    code = "scene_rejected"


Turn = Callable[[list[Message], int], GenerationResult]


def parse_submission(arguments: dict[str, Any]) -> Scene:
    """Model output is untrusted: only plain file names inside the scene folder are accepted."""
    files, cues = arguments.get("files"), arguments.get("cues", {})
    if not isinstance(files, dict) or "Scene.jsx" not in files:
        raise ValueError("files must be an object that includes Scene.jsx")
    if len(files) > MAX_FILES:
        raise ValueError(f"at most {MAX_FILES} files")
    for name, source in files.items():
        if not _FILE_NAME.fullmatch(str(name)) or not isinstance(source, str):
            raise ValueError(f"{name!r} is not a plain .jsx file name with text content")
    if sum(len(s.encode()) for s in files.values()) > MAX_BYTES:
        raise ValueError("the scene files are larger than 200 KB")
    if not isinstance(cues, dict):
        raise ValueError("cues must be an object")
    parsed: dict[str, dict[str, float]] = {}
    for name, cue in cues.items():
        if not isinstance(cue, dict) or not isinstance(cue.get("word"), int):
            raise ValueError(f"cue {name!r} needs an integer word index")
        lead = cue.get("lead", 0.15)
        if not isinstance(lead, int | float):
            raise ValueError(f"cue {name!r} has a lead that is not a number")
        parsed[str(name)] = {"word": cue["word"], "lead": float(lead)}
    return Scene(dict(files), parsed)


def _image(data: bytes) -> ImagePart:
    return ImagePart(data=base64.b64encode(data).decode())


class _Loop:
    def __init__(self, tools: SceneTools, images: bool) -> None:
        self.tools = tools
        self.images = images
        self.scene: Scene | None = None
        self.checked = False
        self.passed = False
        self.failures = 0
        self.reason = "no scene was submitted"

    def check(self, turn: int) -> tuple[str, list[ImagePart]]:
        assert self.scene is not None
        outcome = self.tools.check(self.scene, turn)
        self.checked = True
        self.passed = outcome.passed
        if not outcome.passed:
            self.failures += 1
            self.reason = "; ".join(outcome.problems)[:1500] or "a gate failed"
        report = json.dumps({"passed": outcome.passed, "problems": outcome.problems})
        frame = [_image(outcome.frame)] if outcome.frame and self.images else []
        return report, frame

    def call(self, call: ToolCall, turn: int) -> tuple[ToolResultPart, list[ImagePart]]:
        def result(content: str, error: bool = False) -> ToolResultPart:
            return ToolResultPart(id=call.id, content=content, is_error=error)

        if call.name == "submit_scene":
            try:
                self.scene = parse_submission(call.input)
            except ValueError as error:
                return result(f"rejected: {error}", True), []
            self.checked = False
            return result(f"saved: {len(self.scene.files)} file(s)"), []
        if self.scene is None:
            return result("submit a scene first", True), []
        if call.name == "run_checks":
            report, frame = self.check(turn)
            return result(report), frame
        if call.name == "render_stills":
            times = call.input.get("times")
            if not isinstance(times, list) or not all(isinstance(t, int | float) for t in times):
                return result("times must be a list of seconds", True), []
            stills = self.tools.stills(self.scene, [float(t) for t in times[:MAX_STILLS]], turn)
            if not self.images:
                return result("this model cannot see images; use run_checks"), []
            return result(f"{len(stills)} frame(s) follow"), [_image(s) for s in stills]
        return result(f"there is no tool named {call.name!r}", True), []


def write_scene(
    turn_of: Turn,
    tools: SceneTools,
    opening: Message,
    *,
    retries: int,
    max_turns: int,
    images: bool,
) -> Scene:
    """Return the first submitted scene that passes every gate, within the retry and turn limits."""
    loop = _Loop(tools, images)
    history = [opening]
    for turn in range(max_turns):
        result = turn_of(history, turn)
        if result.stop_reason == "refusal":
            raise SceneRejectedError("the model refused to write the scene")
        # History is only ever appended to; the adapter's own block is passed back unchanged.
        said = result.continuation or TextPart(text=result.content or "(no text)")
        history.append(Message(role="assistant", content=[said]))
        parts: list[TextPart | ImagePart | ToolResultPart] = []
        frames: list[ImagePart] = []
        for call in result.tool_calls:
            started = time.monotonic()
            part, images_ = loop.call(call, turn)
            tools.record(call, part, turn, int((time.monotonic() - started) * 1000))
            parts.append(part)
            frames += images_
            if loop.scene is not None and loop.checked and loop.passed:
                return loop.scene
        if not result.tool_calls:
            if loop.scene is not None and not loop.checked:
                report, frames = loop.check(turn)
                if loop.passed:
                    return loop.scene
                parts.append(TextPart(text=f"Checks failed: {report}. Fix and submit again."))
            else:
                parts.append(TextPart(text="Submit the scene with submit_scene."))
        if loop.failures > retries:
            raise SceneRejectedError(loop.reason)
        history.append(Message(role="user", content=[*parts, *frames]))
    if loop.scene is not None and not loop.checked:
        loop.check(max_turns)
        if loop.passed:
            return loop.scene
    raise SceneRejectedError(f"the turn limit was reached: {loop.reason}")
