"""The HTTP application. It queues work and never runs the workflow itself."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from agentflorence.api import errors
from agentflorence.api.security import LocalOnly


def create_app(ui_dir: Path | None = None) -> FastAPI:
    app = FastAPI(title="AgentFlorence", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(LocalOnly)
    errors.install(app)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    if ui_dir and ui_dir.is_dir():
        app.mount("/", StaticFiles(directory=ui_dir, html=True), name="ui")
    return app
