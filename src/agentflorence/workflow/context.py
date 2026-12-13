"""What a node needs to know about its branch, and journaled model calls for it."""

import asyncio
import hashlib
from dataclasses import dataclass
from typing import Any

from agentflorence.core.plan import canonical_json
from agentflorence.core.prompts import Prompt, PromptLibrary
from agentflorence.core.run_config import ModelParams, RunConfig, StepName
from agentflorence.observability.paid_call import (
    CallContext,
    Outcome,
    PaidCall,
    bound_timeout,
    current_dispatch,
)
from agentflorence.observability.spans import Span
from agentflorence.providers.base import (
    GenerationRequest,
    GenerationResult,
    Message,
    TextPart,
    ToolSpec,
)
from agentflorence.storage import models
from agentflorence.workflow.services import Services

CALL_DEADLINE_S = 600.0


@dataclass(frozen=True)
class BranchContext:
    branch_id: str
    experiment_id: str
    kind: str
    model: str
    config: RunConfig
    article_hash: str
    prompt_versions: dict[str, str]

    def prompt(self, library: PromptLibrary, step: StepName) -> Prompt:
        return library.load(
            step,
            self.config.prompts.get(step),
            recorded_version=self.prompt_versions.get(step),
        )


def load_branch(services: Services, branch_id: str) -> BranchContext:
    with services.sessions() as session:
        branch = session.get_one(models.Branch, branch_id)
        experiment = session.get_one(models.Experiment, branch.experiment_id)
        config = RunConfig.model_validate(experiment.run_config)
        if theme := branch.model_config.get("theme"):
            config = config.model_copy(update={"theme": theme})
        return BranchContext(
            branch_id=branch.id,
            experiment_id=experiment.id,
            kind=branch.kind,
            model=branch.model_config["model"],
            config=config,
            article_hash=experiment.article_hash,
            prompt_versions=experiment.provenance.get("prompts", {}),
        )


def version_of(*inputs: Any) -> str:
    return hashlib.sha256(canonical_json(list(inputs))).hexdigest()[:16]


class StepLLM:
    """Model calls made by one attempt at one step. Call order gives each its stable key."""

    def __init__(
        self,
        services: Services,
        branch: BranchContext,
        span: Span,
        *,
        role: StepName,
        input_version: str,
        model: str | None = None,
    ) -> None:
        self.services = services
        self.branch = branch
        self.span = span
        self.role = role
        self.model = model or branch.model
        self.input_version = input_version
        self.operation = 0

    def generate(
        self,
        system: str,
        messages: list[Message],
        *,
        schema: dict[str, Any] | None = None,
        tools: list[ToolSpec] | None = None,
        turn: int = 0,
    ) -> GenerationResult:
        self.operation += 1
        context = CallContext(
            branch_id=self.branch.branch_id,
            attempt_id=self.span.attempt_id,
            step=self.span.step,
            input_version=self.input_version,
            turn=turn,
            operation=self.operation,
            correlation_id=self.span.correlation_id,
        )
        provider = self.services.providers.for_model(self.model)
        entry = self.services.registry.entry(self.model)
        request = GenerationRequest(
            model=self.model,
            system=system,
            messages=messages,
            output_schema=schema,
            tools=tools or [],
            params=self.branch.config.step_params.get(self.role, ModelParams()),
            correlation_id=context.correlation_id,
            call_key=context.key(),
            deadline=CALL_DEADLINE_S,
        )

        def invoke() -> Outcome:
            deadline = bound_timeout(CALL_DEADLINE_S)
            dispatched = request.model_copy(
                update={"call_key": current_dispatch().call_key, "deadline": deadline}
            )
            result = asyncio.run(asyncio.wait_for(provider.generate(dispatched), timeout=deadline))
            return Outcome(
                response=result.model_dump_json().encode(),
                usage=[
                    (
                        line,
                        f"anthropic/{line.model}"
                        if entry.provider == "anthropic"
                        else entry.price_ref,
                    )
                    for line in result.usage
                ],
                served_model=result.served_model,
                provider_request_id=result.provider_request_id,
                latency_ms=result.latency_ms,
            )

        response = self.services.paid.call(
            PaidCall(
                context=context,
                kind="llm",
                provider=entry.provider,
                model=entry.vendor_model,
                request=request.journal_bytes(),
                quote=lambda: provider.quote(request),
            ),
            invoke,
        )
        return GenerationResult.model_validate_json(response)

    def ask(self, system: str, user: str, schema: dict[str, Any] | None) -> str:
        message = Message(role="user", content=[TextPart(text=user)])
        return self.generate(system, [message], schema=schema).content
