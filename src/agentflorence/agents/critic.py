"""Critique the plan with a fresh context: it sees the plan and the article, nothing else."""

from agentflorence.agents.prompts import Prompt, data_block
from agentflorence.agents.structured import Ask, structured
from agentflorence.core.plan import Critique, Plan, canonical_json


def critique(ask: Ask, prompt: Prompt, *, article: str, plan: Plan) -> Critique:
    user = prompt.user(
        article=data_block("article", article),
        plan=data_block("plan", canonical_json(plan).decode()),
    )
    return structured(ask, prompt.system, user, Critique)
