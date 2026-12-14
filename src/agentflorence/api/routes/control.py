from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from agentflorence.api import service
from agentflorence.api.deps import ApiDeps


class Rerun(BaseModel):
    model_config = ConfigDict(extra="forbid")
    from_step: str


def router(deps: ApiDeps) -> APIRouter:
    routes = APIRouter(prefix="/api")

    @routes.post("/branches/{branch_id}/cancel")
    def cancel(branch_id: str) -> dict[str, str]:
        return service.cancel(deps, branch_id)

    @routes.post("/branches/{branch_id}/resume")
    def resume(branch_id: str) -> dict[str, str]:
        return service.resume(deps, branch_id)

    @routes.post("/branches/{branch_id}/rerun")
    def rerun(branch_id: str, body: Rerun) -> dict[str, str]:
        return service.rerun(deps, branch_id, body.from_step)

    @routes.post("/calls/{call_id}/retry")
    def retry(call_id: str) -> dict[str, str]:
        return service.authorize_retry(deps, call_id)

    return routes
