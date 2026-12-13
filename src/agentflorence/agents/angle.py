"""Propose 2-3 angles, each one idea that fits 20-30 seconds (FR-002)."""

from agentflorence.agents.prompts import Prompt, data_block
from agentflorence.agents.structured import Ask, structured
from agentflorence.core.plan import Angles


def propose(ask: Ask, prompt: Prompt, article: str) -> Angles:
    return structured(
        ask, prompt.system, prompt.user(article=data_block("article", article)), Angles
    )
