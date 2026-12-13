from fastapi import APIRouter

from agentflorence.api import service
from agentflorence.api.deps import ApiDeps


def router(deps: ApiDeps) -> APIRouter:
    routes = APIRouter(prefix="/api")

    @routes.post("/branches/{branch_id}/cancel")
    def cancel(branch_id: str) -> dict[str, str]:
        return service.cancel(deps, branch_id)

    @routes.post("/branches/{branch_id}/resume")
    def resume(branch_id: str) -> dict[str, str]:
        return service.resume(deps, branch_id)

    @routes.post("/calls/{call_id}/retry")
    def retry(call_id: str) -> dict[str, str]:
        return service.authorize_retry(deps, call_id)

    return routes
