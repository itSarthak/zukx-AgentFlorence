from typing import Any

from fastapi import APIRouter

from agentflorence.api import service
from agentflorence.api.deps import ApiDeps


def router(deps: ApiDeps) -> APIRouter:
    routes = APIRouter(prefix="/api")

    @routes.post("/preflight")
    def preflight(body: dict[str, Any]) -> dict[str, Any]:
        return service.preflight(deps, body)

    return routes
