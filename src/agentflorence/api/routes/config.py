from typing import Any

from fastapi import APIRouter

from agentflorence.api import service
from agentflorence.api.deps import ApiDeps


def router(deps: ApiDeps) -> APIRouter:
    routes = APIRouter(prefix="/api")

    @routes.get("/config/schema")
    def config_schema() -> dict[str, Any]:
        return service.config_schema(deps)

    @routes.get("/models")
    def models() -> list[dict[str, Any]]:
        return service.models_list(deps)

    @routes.get("/themes")
    def themes() -> list[dict[str, Any]]:
        return service.themes(deps)

    return routes
