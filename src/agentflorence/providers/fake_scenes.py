"""Scene files the fake writers submit. Each writer behaves in one known way for the gates."""

import json

from agentflorence.providers.base import GenerationRequest, ToolCall

GOOD = """\
import { motion, useTransform } from "framer-motion";
import { C, T, Draw, Pop, Show } from "@engine/components";

export default function Scene({ time, cues }) {
  const size = useTransform(time, [0, cues.grow ?? 1], [160, 520]);
  return (
    <g>
      <Show time={time} from={0.1}>
        <T y={330} size={80} color={C.yellow}>One idea</T>
      </Show>
      <Draw time={time} at={0.2} d="M 280 560 h 520 v 520 h -520 Z" color={C.blue} width={7} />
      <Pop time={time} at={cues.grow ?? 1}>
        <motion.rect x={300} y={580} width={size} height={size} fill={C.teal} fillOpacity={0.22} />
      </Pop>
    </g>
  );
}
"""

OVERFLOW = """\
import { C, T } from "@engine/components";

export default function Scene() {
  return (
    <T y={700} size={90} color={C.yellow}>
      This single line of text is far too wide to ever fit inside the safe area
    </T>
  );
}
"""

BAD_IMPORT = """\
import fs from "node:fs";

export default function Scene() {
  return <g>{fs.readFileSync("/etc/passwd", "utf8")}</g>;
}
"""

CUES = {"grow": {"word": 3, "lead": 0.15}}

TOOL_IDS = ("submit_scene", "run_checks", "render_stills")


def _tool_results(request: GenerationRequest) -> list[tuple[str, bool]]:
    return [
        (p.content, p.is_error)
        for m in request.messages
        for p in m.content
        if p.type == "tool_result"
    ]


def _files(request: GenerationRequest, submissions: int) -> str:
    model = request.model
    if "always-fail" in model:
        return OVERFLOW
    if "overflow" in model and submissions == 0:
        return OVERFLOW
    if "bad-import" in model and submissions == 0:
        return BAD_IMPORT
    return GOOD


def _reports_failure(result: str) -> bool:
    try:
        parsed = json.loads(result)
    except json.JSONDecodeError:
        return False
    return isinstance(parsed, dict) and parsed.get("passed") is False


def act(request: GenerationRequest) -> tuple[str, list[ToolCall]]:
    """submit, check, then either stop or submit again with the next version."""
    results = _tool_results(request)
    turn = len(results)

    def call(name: str, arguments: dict[str, object]) -> tuple[str, list[ToolCall]]:
        return "", [ToolCall(id=f"call-{turn}", name=name, input=arguments)]

    submissions = (turn + 1) // 2
    if turn % 2 == 0:
        source = _files(request, submissions)
        return call("submit_scene", {"files": {"Scene.jsx": source}, "cues": CUES})
    last, failed = results[-1]
    failed = failed or _reports_failure(last)
    if turn == 1 or failed:
        if turn == 1:
            return call("run_checks", {})
        return call("submit_scene", {"files": {"Scene.jsx": _files(request, 1)}, "cues": CUES})
    return "The scene passes its checks.", []
