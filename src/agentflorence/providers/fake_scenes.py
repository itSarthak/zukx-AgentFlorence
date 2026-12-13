"""Scene files the fake writers submit. Each writer behaves in one known way for the gates."""

import json

from agentflorence.providers.base import GenerationRequest, Message, ToolCall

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


def _results(message: Message) -> list[str]:
    return [
        p.content if p.type == "tool_result" else p.text.removeprefix("submit_scene: ")
        for p in message.content
        if p.type == "tool_result" or (p.type == "text" and p.text.startswith("submit_scene: "))
    ]


def _source(model: str, submissions: int) -> str:
    if "always-fail" in model:
        return OVERFLOW
    if "overflow" in model and submissions == 0:
        return OVERFLOW
    if "bad-import" in model and submissions == 0:
        return BAD_IMPORT
    return GOOD


def act(request: GenerationRequest) -> tuple[str, list[ToolCall]]:
    """Submit, then check; submit the next version after a failure; otherwise stop."""
    saved = sum(r.startswith("saved") for m in request.messages for r in _results(m))
    last = _results(request.messages[-1])

    def call(name: str, arguments: dict[str, object]) -> tuple[str, list[ToolCall]]:
        if not request.tools:
            return json.dumps({"action": {"name": name, "input": arguments}}), []
        return "", [ToolCall(id=f"call-{len(request.messages)}", name=name, input=arguments)]

    if last and last[0].startswith("saved"):
        return call("run_checks", {})
    text = "".join(p.text for p in request.messages[-1].content if p.type == "text")
    if len(request.messages) == 1 or "Checks failed" in text or (last and saved):
        source = _source(request.model, saved)
        return call(
            "submit_scene",
            {
                "files": [{"name": "Scene.jsx", "source": source}],
                "cues": [{"name": name, **cue} for name, cue in CUES.items()],
            },
        )
    return "Nothing more to change.", []
