import json
from typing import Any

from fastapi import APIRouter, Response

from agentflorence.api import history
from agentflorence.api.deps import ApiDeps


def router(deps: ApiDeps) -> APIRouter:
    routes = APIRouter(prefix="/api")

    @routes.get("/runs")
    def runs() -> list[dict[str, Any]]:
        return history.runs(deps)

    @routes.get("/runs/{run_id}/trace")
    def trace(run_id: str) -> dict[str, Any]:
        return history.trace(deps, run_id)

    @routes.get("/runs/{run_id}/export.json")
    def export_run(run_id: str) -> Response:
        record = history.export_run(deps, run_id)
        headers = {"Content-Disposition": f'attachment; filename="run-{record["run"]["id"]}.json"'}
        return Response(json.dumps(record), media_type="application/json", headers=headers)

    @routes.get("/history.csv")
    def export_history() -> Response:
        headers = {"Content-Disposition": 'attachment; filename="history.csv"'}
        return Response(history.history_csv(deps), media_type="text/csv", headers=headers)

    return routes
