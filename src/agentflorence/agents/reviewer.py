"""A reviewer with a fresh context checks frames against the plan and the theme (FR-010)."""

import base64
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from agentflorence.agents.prompts import Prompt, data_block
from agentflorence.agents.structured import InvalidModelOutputError, schema_for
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


def review(
    generate: Any,
    prompt: Prompt,
    *,
    plan: Plan,
    checklist: str,
    frames: list[tuple[float, bytes]],
) -> list[Note]:
    times = ", ".join(f"frame {round(t * 30)} at {t:.1f} s" for t, _ in frames)
    text = prompt.user(
        plan=data_block("plan", canonical_json(plan).decode()), checklist=checklist, times=times
    )
    content: list[TextPart | ImagePart] = [TextPart(text=text)]
    content += [ImagePart(data=base64.b64encode(f).decode()) for _, f in frames]
    result: GenerationResult = generate(
        prompt.system, [Message(role="user", content=list(content))], schema=schema_for(Review)
    )
    try:
        return Review.model_validate_json(result.content).findings
    except ValidationError as error:
        raise InvalidModelOutputError("the reviewer did not return a valid review") from error
