"""A reviewer with a fresh context checks frames against the plan and the theme (FR-010)."""

import base64
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict

from agentflorence.agents.prompts import Prompt, data_block
from agentflorence.agents.structured import InvalidModelOutputError, structured
from agentflorence.core.plan import Plan, canonical_json
from agentflorence.providers.base import GenerationResult, ImagePart, Message, TextPart


class Note(BaseModel):
    model_config = ConfigDict(extra="forbid")
    severity: Literal["major", "minor"]
    text: str
    frame: int | None = None


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    findings: list[Note]


class Generate(Protocol):
    def __call__(
        self,
        system: str,
        messages: list[Message],
        *,
        schema: dict[str, Any] | None = None,
        turn: int = 0,
    ) -> GenerationResult: ...


def diagnostics(findings: list[Note]) -> str:
    return "\n".join(
        f"{note.severity}, frame {note.frame}: {note.text}"
        if note.frame is not None
        else f"{note.severity}: {note.text}"
        for note in findings
    )


def review(
    generate: Generate,
    prompt: Prompt,
    *,
    plan: Plan,
    checklist: str,
    frames: list[tuple[float, bytes]],
    turn: int = 0,
) -> list[Note]:
    times = ", ".join(f"frame {round(t * 30)} at {t:.1f} s" for t, _ in frames)
    text = prompt.user(
        plan=data_block("plan", canonical_json(plan).decode()), checklist=checklist, times=times
    )
    images = [ImagePart(data=base64.b64encode(frame).decode()) for _, frame in frames]

    def ask(system: str, user: str, schema: dict[str, Any] | None) -> str:
        result = generate(
            system,
            [Message(role="user", content=[TextPart(text=user), *images])],
            schema=schema,
            turn=turn,
        )
        if result.stop_reason == "refusal":
            raise InvalidModelOutputError("the reviewer refused the request")
        return result.content

    return structured(ask, prompt.system, text, Review).findings
