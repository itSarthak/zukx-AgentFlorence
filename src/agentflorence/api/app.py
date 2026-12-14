"""The HTTP application. It queues work and never runs the workflow itself."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from agentflorence.api import errors
from agentflorence.api.deps import ApiDeps
from agentflorence.api.routes import (
    config,
    control,
    events,
    history,
    live,
    pauses,
    preflight,
    runs,
)
from agentflorence.api.security import LocalOnly


def create_app(deps: ApiDeps | None = None, ui_dir: Path | None = None) -> FastAPI:
    app = FastAPI(title="AgentFlorence", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(LocalOnly)
    errors.install(app)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    if deps is not None:
        for module in (config, preflight, runs, pauses, events, history, control, live):
            app.include_router(module.router(deps))
    if ui_dir and ui_dir.is_dir():
        app.mount("/", StaticFiles(directory=ui_dir, html=True), name="ui")
    return app


def main() -> None:
    import os

    import uvicorn

    from agentflorence.core.settings import Settings
    from agentflorence.observability.logging import configure_logging
    from agentflorence.storage.db import migrate

    settings = Settings()
    configure_logging()
    migrate(settings.database_url)
    app = create_app(ApiDeps.build(settings), Path(settings.ui_dir))
    # Compose publishes this port on loopback only; the host binding is set there.
    uvicorn.run(app, host=os.environ.get("API_BIND", "127.0.0.1"), port=8000)


if __name__ == "__main__":
    main()
