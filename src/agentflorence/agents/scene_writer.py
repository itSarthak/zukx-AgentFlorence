"""The writer loop: submit, check, look, fix. The workflow's checks decide, never the writer."""

import base64
import json
import math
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
# Replies in a row that may ask for nothing new. Every reply is paid for.
MAX_STALLED_REPLIES = 4


def _object(**properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _array(items: dict[str, Any]) -> dict[str, Any]:
    return {"type": "array", "items": items}


TOOLS = [
    ToolSpec(
        name="submit_scene",
        description="Replace the scene folder with these files and cues.",
        input_schema=_object(
            files=_array(_object(name={"type": "string"}, source={"type": "string"})),
            cues=_array(
                _object(
                    name={"type": "string"},
                    word={"type": "integer"},
                    lead={"type": "number"},
                )
            ),
        ),
    ),
    ToolSpec(
        name="run_checks",
        description="Run every automated gate on the submitted scene.",
        input_schema=_object(),
    ),
    ToolSpec(
        name="render_stills",
        description="Render frames of the submitted scene at these times in seconds.",
        input_schema=_object(times=_array({"type": "number"})),
    ),
]

ACTION_SCHEMA = {
    "title": "SceneAction",
    **_object(
        action={
            "anyOf": [
                _object(name={"type": "string", "enum": [tool.name]}, input=tool.input_schema)
                for tool in TOOLS
            ]
        }
    ),
}


@dataclass(frozen=True)
class Scene:
    files: dict[str, str]
    cues: dict[str, dict[str, float]]


@dataclass(frozen=True)
class Checked:
    passed: bool
    problems: list[str] = field(default_factory=list)
    frame: bytes | None = None
    frame_time: float = 0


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
    files, cues = arguments.get("files"), arguments.get("cues")
    if set(arguments) != {"files", "cues"} or not isinstance(files, list):
        raise ValueError("submit_scene needs files and cues arrays")
    if len(files) > MAX_FILES:
        raise ValueError(f"at most {MAX_FILES} files")
    sources: dict[str, str] = {}
    for file in files:
        if not isinstance(file, dict) or set(file) != {"name", "source"}:
            raise ValueError("each file needs a name and source")
        name, source = file["name"], file["source"]
        if (
            not isinstance(name, str)
            or not _FILE_NAME.fullmatch(name)
            or not isinstance(source, str)
        ):
            raise ValueError("use plain .jsx file names with text content")
        if name in sources:
            raise ValueError(f"duplicate file {name!r}")
        sources[name] = source
    if "Scene.jsx" not in sources:
        raise ValueError("files must include Scene.jsx")
    if sum(len(source.encode()) for source in sources.values()) > MAX_BYTES:
        raise ValueError("the scene files are larger than 200 KB")
    if not isinstance(cues, list):
        raise ValueError("cues must be an array")
    parsed: dict[str, dict[str, float]] = {}
    for cue in cues:
        if not isinstance(cue, dict) or set(cue) != {"name", "word", "lead"}:
            raise ValueError("each cue needs a name, word and lead")
        name, word, lead = cue["name"], cue["word"], cue["lead"]
        if not isinstance(name, str) or not name or name in parsed or type(word) is not int:
            raise ValueError("each cue needs a unique name and integer word index")
        if not _finite_number(lead):
            raise ValueError(f"cue {name!r} needs a finite numeric lead")
        parsed[name] = {"word": word, "lead": float(lead)}
    return Scene(sources, parsed)


def _finite_number(value: object) -> bool:
    # JSON booleans are distinct from seconds, even though bool subclasses int in Python.
    try:
        return (
            isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)
        )
    except OverflowError:
        return False


def _json_action(content: str, turn: int) -> ToolCall:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip())
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    action = value.get("action")
    if (
        set(value) != {"action"}
        or not isinstance(action, dict)
        or set(action) != {"name", "input"}
        or not isinstance(action["name"], str)
        or not isinstance(action["input"], dict)
    ):
        raise ValueError("expected an action with a name and input")
    return ToolCall(id=f"json-{turn}", **action)


def _image(data: bytes) -> ImagePart:
    return ImagePart(data=base64.b64encode(data).decode())


class _Loop:
    def __init__(
        self,
        tools: SceneTools,
        images: bool,
        diagnose: Callable[[list[tuple[float, bytes]], int], str] | None,
    ) -> None:
        self.tools = tools
        self.images = images
        self.diagnose = diagnose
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
        detail = {"passed": outcome.passed, "problems": outcome.problems}
        if outcome.frame and not self.images and self.diagnose is not None:
            detail["reviewer_diagnostics"] = self.diagnose(
                [(outcome.frame_time, outcome.frame)], turn
            )
        report = json.dumps(detail)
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
            if call.input:
                return result("run_checks takes no arguments", True), []
            report, frame = self.check(turn)
            return result(report), frame
        if call.name == "render_stills":
            times = call.input.get("times")
            if (
                set(call.input) != {"times"}
                or not isinstance(times, list)
                or not 1 <= len(times) <= MAX_STILLS
                or not all(_finite_number(t) for t in times)
            ):
                return result("times must be a list of one to six finite seconds", True), []
            seconds = [float(t) for t in times]
            if not self.images and self.diagnose is None:
                return result("use run_checks and the written reviewer findings"), []
            stills = self.tools.stills(self.scene, seconds, turn)
            if not self.images and self.diagnose is not None:
                return result(self.diagnose(list(zip(seconds, stills, strict=False)), turn)), []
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
    native_tools: bool = True,
    diagnose: Callable[[list[tuple[float, bytes]], int], str] | None = None,
) -> Scene:
    """Return the first submitted scene that passes every gate, within the retry and turn limits."""
    loop = _Loop(tools, images, diagnose)
    history = [opening]
    asked: set[str] = set()
    stalled = 0
    cut_off = False
    for turn in range(max_turns):
        result = turn_of(list(history), turn)
        if result.stop_reason == "refusal":
            raise SceneRejectedError("the model refused to write the scene")
        # History is only ever appended to; the adapter's own block is passed back unchanged.
        # A cut-off reply may hold a tool call that will never get a result, which the
        # provider would refuse to read back, so only its text is kept.
        cut_off = result.stop_reason == "max_tokens"
        said = (None if cut_off else result.continuation) or TextPart(
            text=result.content or "(no text)"
        )
        history.append(Message(role="assistant", content=[said]))
        parts: list[TextPart | ImagePart | ToolResultPart] = []
        frames: list[ImagePart] = []
        calls = result.tool_calls
        unreadable = False
        if not native_tools and not cut_off:
            try:
                calls = [_json_action(result.content, turn)]
            except ValueError:
                calls, unreadable = [], True
        new = {f"{call.name} {json.dumps(call.input, sort_keys=True)}" for call in calls} - asked
        asked |= new
        failures = loop.failures
        for call in calls:
            started = time.monotonic()
            part, images_ = loop.call(call, turn)
            tools.record(call, part, turn, int((time.monotonic() - started) * 1000))
            if native_tools:
                parts.append(part)
            else:
                parts.append(TextPart(text=f"{call.name}: {part.content}"))
            frames += images_
        # A writer that asked for frames gets to see them before its scene is accepted.
        looking = any(call.name == "render_stills" for call in calls)
        if loop.scene is not None and loop.checked and loop.passed and not looking:
            return loop.scene
        if not calls:
            if unreadable:
                parts.append(TextPart(text="Reply with one JSON action containing name and input."))
            elif cut_off:
                parts.append(TextPart(text="Your reply was cut off. Submit a shorter scene."))
            elif loop.scene is not None and not loop.checked:
                report, frames = loop.check(turn)
                if loop.passed:
                    return loop.scene
                parts.append(TextPart(text=f"Checks failed: {report}. Fix and submit again."))
            else:
                parts.append(TextPart(text="Submit the scene with submit_scene."))
        if loop.failures > retries:
            raise SceneRejectedError(loop.reason)
        # Going round in circles: nothing new was asked for and nothing new was learned. Failed
        # checks are limited by `retries` above, so a turn that ran one does not count.
        stalled = 0 if new or loop.failures > failures else stalled + 1
        if stalled >= MAX_STALLED_REPLIES:
            break
        history.append(Message(role="user", content=[*parts, *frames]))
    if loop.scene is not None and not loop.checked:
        loop.check(max_turns)
    if loop.scene is not None and loop.checked and loop.passed:
        return loop.scene
    if stalled >= MAX_STALLED_REPLIES:
        limit = " (it kept hitting its reply limit)" if cut_off else ""
        raise SceneRejectedError(
            f"the model made no progress in {stalled} replies in a row{limit}; "
            "lower its effort or choose another model"
        )
    raise SceneRejectedError(f"the turn limit was reached: {loop.reason}")
