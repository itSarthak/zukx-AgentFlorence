"""Steps done once before a run splits: angles, plan, critique and the plan."""

from typing import Any

from agentflorence.agents import angle, critic, planner
from agentflorence.core.plan import Critique, Plan, canonical_json
from agentflorence.core.run_config import StepName
from agentflorence.storage.queue import lock_branch
from agentflorence.storage.versions import add_plan_version
from agentflorence.workflow.context import BranchContext, StepLLM, load_branch, version_of
from agentflorence.workflow.services import Services
from agentflorence.workflow.state import RunState


def _article(services: Services, branch: BranchContext) -> str:
    return services.artifacts.get(branch.article_hash).decode()


def ingest(services: Services, state: RunState) -> dict[str, Any]:
    branch = load_branch(services, state["branch_id"])
    _article(services, branch)  # fails here, before anything is spent, if the bytes are damaged
    return {"article_hash": branch.article_hash}


def angles(services: Services, state: RunState) -> dict[str, Any]:
    branch = load_branch(services, state["branch_id"])
    prompt = services.prompts.load("angle", branch.config.prompts.get(StepName.angle))
    with services.spans.attempt(branch.branch_id, "angles") as span:
        llm = StepLLM(
            services,
            branch,
            span,
            role=StepName.angle,
            input_version=version_of(branch.article_hash, prompt.version),
        )
        result = angle.propose(llm.ask, prompt, _article(services, branch))
        digest = services.artifacts.put(canonical_json(result), "application/json")
    return {"angles_hash": digest}


def plan(services: Services, state: RunState) -> dict[str, Any]:
    branch = load_branch(services, state["branch_id"])
    config = branch.config
    prompt = services.prompts.load("planner", config.prompts.get(StepName.planner))
    instructions = "\n".join(filter(None, [config.script_instructions, config.audio_instructions]))
    with services.spans.attempt(branch.branch_id, "plan") as span:
        llm = StepLLM(
            services,
            branch,
            span,
            role=StepName.planner,
            input_version=version_of(
                branch.article_hash, state["angle"], prompt.version, instructions
            ),
        )
        draft = planner.write_plan(
            llm.ask,
            prompt,
            article=_article(services, branch),
            angle=state["angle"],
            additions=[],
            instructions=instructions,
        )
        digest = services.artifacts.put(canonical_json(draft), "application/json")
    return {"draft_hash": digest}


def critique(services: Services, state: RunState) -> dict[str, Any]:
    branch = load_branch(services, state["branch_id"])
    config = branch.config
    critic_prompt = services.prompts.load("critic", config.prompts.get(StepName.critic))
    planner_prompt = services.prompts.load("planner", config.prompts.get(StepName.planner))
    article = _article(services, branch)
    draft = Plan.model_validate_json(services.artifacts.get(state["draft_hash"]))
    with services.spans.attempt(branch.branch_id, "critique") as span:
        reviewer = StepLLM(
            services,
            branch,
            span,
            role=StepName.critic,
            input_version=version_of(state["draft_hash"], critic_prompt.version),
        )
        findings: Critique = critic.critique(
            reviewer.ask, critic_prompt, article=article, plan=draft
        )
        critique_hash = services.artifacts.put(canonical_json(findings), "application/json")
        writer = StepLLM(
            services,
            branch,
            span,
            role=StepName.planner,
            input_version=version_of(state["draft_hash"], critique_hash, planner_prompt.version),
        )
        # Offset so the revision's keys never collide with the critic's in this attempt.
        writer.operation = 100
        revised = planner.revise(
            writer.ask,
            planner_prompt,
            article=article,
            angle=state["angle"],
            draft=draft,
            critique=findings,
        )
        digest = services.artifacts.put(canonical_json(revised), "application/json")
        with services.sessions.begin() as session:
            lock_branch(session, branch.branch_id)
            version = add_plan_version(session, branch.branch_id, digest, "model")
    return {"plan_version_id": version.id, "critique_hash": critique_hash}
