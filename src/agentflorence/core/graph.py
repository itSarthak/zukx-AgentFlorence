"""The workflow's shape. The worker builds LangGraph from it and the screens draw it."""

from itertools import pairwise

# Steps done once before a run splits, then the steps each branch does for itself.
UPSTREAM = (
    "ingest",
    "angles",
    "angle_pause",
    "research",
    "research_pause",
    "plan",
    "critique",
    "approval_pause",
    "narration",
)
PRODUCTION = ("scene", "review", "render", "deliver")
STEPS = (*UPSTREAM, *PRODUCTION)

START, END = "__start__", "__end__"
# Research is not built yet; its nodes only hold its place.
PLACEHOLDERS = frozenset({"research", "research_pause"})
PAUSES = frozenset({"angle_pause", "research_pause", "approval_pause"})
# Delivery only records the render, so doing it again would change nothing.
RERUNNABLE = tuple(s for s in STEPS if s not in PLACEHOLDERS and s != "deliver")

# (source, target, taken only when a routing function chooses it)
EDGES: tuple[tuple[str, str, bool], ...] = (
    (START, "ingest", True),
    (START, "scene", True),
    *((a, b, False) for a, b in pairwise(UPSTREAM)),
    ("narration", "approval_pause", True),
    ("narration", "scene", True),
    ("narration", END, True),
    *((a, b, False) for a, b in pairwise(PRODUCTION)),
    (PRODUCTION[-1], END, False),
)


def kind_of(step: str) -> str:
    if step in PLACEHOLDERS:
        return "placeholder"
    return "pause" if step in PAUSES else "step"
