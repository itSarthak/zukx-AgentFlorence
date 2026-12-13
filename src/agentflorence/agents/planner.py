"""Write the plan, then apply the critic's findings once (FR-004, FR-005)."""

from agentflorence.agents.prompts import Prompt, data_block
from agentflorence.agents.structured import Ask, structured
from agentflorence.core.plan import Critique, Plan, canonical_json


def write_plan(
    ask: Ask,
    prompt: Prompt,
    *,
    article: str,
    angle: str,
    additions: list[str],
    instructions: str,
) -> Plan:
    user = prompt.user(
        article=data_block("article", article),
        angle=data_block("angle", angle),
        additions=data_block("additions", "\n".join(additions)) if additions else "",
        instructions=instructions,
    )
    return structured(ask, prompt.system, user, Plan)


def revise(
    ask: Ask, prompt: Prompt, *, article: str, angle: str, draft: Plan, critique: Critique
) -> Plan:
    if not critique.findings:
        return draft
    user = prompt.user(
        "revise",
        article=data_block("article", article),
        angle=data_block("angle", angle),
        plan=data_block("plan", canonical_json(draft).decode()),
        findings=data_block("findings", canonical_json(critique).decode()),
    )
    return structured(ask, prompt.system, user, Plan)
