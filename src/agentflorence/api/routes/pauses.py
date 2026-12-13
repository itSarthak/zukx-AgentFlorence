from typing import Any

from fastapi import APIRouter, Header
from pydantic import BaseModel, ConfigDict, Field

from agentflorence.api import service
from agentflorence.api.deps import ApiDeps


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    input_hash: str
    decision: str
    edits: dict[str, Any] = Field(default_factory=dict)


def router(deps: ApiDeps) -> APIRouter:
    routes = APIRouter(prefix="/api")

    @routes.post("/pauses/{pause_id}/decision")
    def decide(
        pause_id: str, body: Decision, x_agentflorence_client: str = Header()
    ) -> dict[str, str]:
        return service.decide(
            deps,
            pause_id,
            input_hash=body.input_hash,
            decision=body.decision,
            edits=body.edits,
            client=x_agentflorence_client,
        )

    return routes
