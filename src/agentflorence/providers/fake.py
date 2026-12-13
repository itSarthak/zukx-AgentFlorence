"""A deterministic, priced stand-in model, so the whole workflow runs with no keys (FR-046)."""

import hashlib
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from agentflorence.core.money import Money
from agentflorence.core.usage import UsageLine
from agentflorence.observability.cost import PriceList
from agentflorence.providers import fake_scenes
from agentflorence.providers.base import (
    Capabilities,
    Continuation,
    GenerationRequest,
    GenerationResult,
    ToolCall,
    quote_tokens,
)
from agentflorence.providers.registry import Registry

PRICE_REF = "fake/llm"
DEFAULT_MAX_OUTPUT = 4000
Responder = Callable[[GenerationRequest], str]

_FILLER = (
    "Watch the diagram change as each part takes its turn.",
    "Nothing is added that the article does not say.",
    "Each step follows from the one before it.",
    "That is the whole idea in one picture.",
    "Keep this shape in mind the next time you meet it.",
)


def request_text(request: GenerationRequest) -> str:
    return "\n".join(p.text for m in request.messages for p in m.content if p.type == "text")


def tagged(text: str, tag: str) -> str:
    found = re.search(rf"<{tag}>\n?(.*?)\n?</{tag}>", text, re.DOTALL)
    return found.group(1) if found else ""


def _sentences(article: str) -> list[str]:
    body = " ".join(
        line for line in article.splitlines() if line.strip() and not line.startswith("#")
    )
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", body) if len(s.split()) >= 3]


def _angles(request: GenerationRequest) -> dict[str, Any]:
    sentences = _sentences(tagged(request_text(request), "article")) or [
        "The article has one idea."
    ]
    picks = [sentences[0], sentences[len(sentences) // 2], sentences[-1]]
    unique = list(dict.fromkeys(picks))
    if len(unique) < 2:
        unique.append("Why it matters in practice.")
    return {
        "angles": [{"title": " ".join(s.split()[:7]).rstrip(".,!?"), "idea": s} for s in unique[:3]]
    }


def _plan(request: GenerationRequest) -> dict[str, Any]:
    text = request_text(request)
    sentences = _sentences(tagged(text, "article"))
    idea = tagged(text, "angle")
    lines: list[str] = []
    words = 0
    for sentence in [idea, *sentences, *_FILLER, *_FILLER]:
        count = len(sentence.split())
        if not sentence or sentence in lines or words + count > 90:
            continue
        lines.append(sentence)
        words += count
        if words >= 70:
            break
    return {
        "lines": [
            {
                "text": line,
                "diagram_change": f"the square gains part {i + 1}",
                "appears": "one labelled block",
                "leaves": "the previous label",
                "carries_over": "the outline square",
                "colour_roles": {"primary": "the square", "focus": "the new block"},
                "readout": " ".join(line.split()[:3]).rstrip(".,!?"),
            }
            for i, line in enumerate(lines)
        ]
    }


def _critique(request: GenerationRequest) -> dict[str, Any]:
    return {
        "findings": [{"line": 1, "problem": "the hook could be sharper", "fix": "lead with it"}]
    }


def _review(request: GenerationRequest) -> dict[str, Any]:
    if "picky" in request.model:
        return {
            "findings": [{"severity": "minor", "text": "the readout feels crowded", "frame": 30}]
        }
    return {"findings": []}


def _additions(request: GenerationRequest) -> dict[str, Any]:
    hits = json.loads(tagged(request_text(request), "search_results") or "[]")
    additions = [{"claim": h["snippet"], "source_url": h["url"]} for h in hits[:2]]
    additions.append({"claim": "An unsourced claim.", "source_url": "https://invented.test/x"})
    return {"additions": additions}


_STRUCTURED: dict[str, Callable[[GenerationRequest], dict[str, Any]]] = {
    "Angles": _angles,
    "Plan": _plan,
    "Critique": _critique,
    "Review": _review,
    "Additions": _additions,
}


class FakeLLM:
    def __init__(
        self,
        prices: PriceList,
        registry: Registry | None = None,
        script: dict[str, Responder] | None = None,
    ) -> None:
        self.prices = prices
        self.registry = registry
        self.script = script or {}
        self.requests: list[GenerationRequest] = []

    def capabilities(self, model: str) -> Capabilities:
        if self.registry:
            return self.registry.entry(model).capabilities
        return Capabilities(image_input=True, native_tools=True, structured_output=True)

    def _max_output(self, request: GenerationRequest) -> int:
        limit = (
            self.registry.entry(request.model).max_output_tokens
            if self.registry
            else DEFAULT_MAX_OUTPUT
        )
        return min(request.params.max_output_tokens or limit, limit)

    def quote(self, request: GenerationRequest) -> Money:
        return quote_tokens(
            self.prices, PRICE_REF, request, self._max_output(request), datetime.now(UTC)
        )

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        self.requests.append(request)
        digest = hashlib.sha256(request.journal_bytes()).hexdigest()[:16]
        content, calls = self._answer(request)
        output = json.dumps([content, [c.model_dump() for c in calls]])
        usage = UsageLine(
            model=request.model,
            input_tokens=len(request.journal_bytes()) // 4,
            cache_read_tokens=0,
            cache_write_tokens=0,
            output_tokens=min(len(output) // 4 + 1, self._max_output(request)),
            reasoning_tokens=0,
        )
        return GenerationResult(
            content=content,
            tool_calls=calls,
            stop_reason="tool_use" if calls else "end",
            usage=[usage],
            provider_request_id=f"fake-{digest}",
            latency_ms=1,
            served_model=request.model,
            continuation=Continuation(
                adapter="fake",
                data={"content": content, "tool_calls": [c.model_dump() for c in calls]},
            ),
        )

    def _answer(self, request: GenerationRequest) -> tuple[str, list[ToolCall]]:
        title = (request.output_schema or {}).get("title", "")
        if request.tools or title == "SceneAction":
            return fake_scenes.act(request)
        if title in self.script:
            return self.script[title](request), []
        if title in _STRUCTURED:
            return json.dumps(_STRUCTURED[title](request)), []
        return "ok", []
