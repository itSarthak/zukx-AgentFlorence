from typing import Any

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field

from agentflorence.api import service
from agentflorence.api.deps import ApiDeps


class Start(BaseModel):
    model_config = ConfigDict(extra="forbid")
    article: str
    config: dict[str, Any]


class Rating(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rating: int
    note: str = Field(default="", max_length=2000)


def router(deps: ApiDeps) -> APIRouter:
    routes = APIRouter(prefix="/api")

    @routes.post("/runs")
    def start(body: Start) -> dict[str, str]:
        return service.start(deps, body.article, body.config)

    @routes.get("/runs")
    def runs() -> list[dict[str, Any]]:
        return service.runs(deps)

    @routes.get("/runs/{run_id}")
    def inspect(run_id: str) -> dict[str, Any]:
        return service.inspect(deps, run_id)

    @routes.put("/branches/{branch_id}/rating")
    def rate(branch_id: str, body: Rating) -> dict[str, Any]:
        return service.rate(deps, branch_id, body.rating, body.note)

    @routes.get("/artifacts/{digest}")
    def artifact(digest: str) -> Response:
        data = deps.artifacts.get(digest)
        media_type = deps.artifacts.media_type(digest)
        headers = {"X-Content-Type-Options": "nosniff"}
        # Generated source must never be run or rendered by the browser from this origin.
        if not media_type.startswith(("video/", "audio/", "image/png", "application/json")):
            headers["Content-Disposition"] = "attachment"
        return Response(data, media_type=media_type, headers=headers)

    return routes
