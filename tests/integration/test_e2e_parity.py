"""The notebook's own cells, run against a live API and worker, then read from the web client."""

import ast
import json
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn

from agentflorence.api.app import create_app
from agentflorence.api.client import ApiClient
from agentflorence.api.deps import ApiDeps
from tests.support.harness import ROOT, Harness

pytestmark = [pytest.mark.integration, pytest.mark.e2e]
NOTEBOOK = ROOT / "notebooks" / "01_run_and_compare.ipynb"


def cells() -> list[str]:
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    return ["".join(c["source"]) for c in notebook["cells"] if c["cell_type"] == "code"]


def test_notebook_holds_only_configuration_calls_and_display() -> None:
    allowed = {"agentflorence", "IPython", "os", "json"}
    for source in cells():
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert {a.name.split(".")[0] for a in node.names} <= allowed
            if isinstance(node, ast.ImportFrom):
                assert str(node.module).split(".")[0] in allowed
                if str(node.module).startswith("agentflorence"):
                    assert node.module == "agentflorence.api.client"
            if isinstance(node, ast.FunctionDef):
                assert len(node.body) <= 5, node.name
            assert not isinstance(node, ast.ClassDef)


@pytest.fixture
def server(app: Harness, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    with socket.socket() as handle:
        handle.bind(("127.0.0.1", 0))
        port = handle.getsockname()[1]
    # The host check names port 8000, so the test port is added to the list for this server.
    monkeypatch.setattr(
        "agentflorence.api.security.ALLOWED_HOSTS", frozenset({f"127.0.0.1:{port}"})
    )
    application = create_app(deps=ApiDeps.build(app.services.settings))
    live = uvicorn.Server(uvicorn.Config(application, port=port, log_level="warning"))
    stop = threading.Event()

    def work() -> None:
        while not stop.is_set():
            if not app.worker.run_once():
                time.sleep(0.05)

    threads = [threading.Thread(target=live.run), threading.Thread(target=work)]
    for thread in threads:
        thread.start()
    url = f"http://127.0.0.1:{port}"
    for _ in range(200):
        try:
            httpx.get(f"{url}/api/health", timeout=1)
            break
        except httpx.HTTPError:
            time.sleep(0.05)
    yield url
    stop.set()
    live.should_exit = True
    for thread in threads:
        thread.join(timeout=30)


def test_the_notebook_completes_a_run_that_the_web_client_reads_identically(
    server: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("API_URL", server)
    monkeypatch.chdir(tmp_path)
    scope: dict[str, Any] = {}
    for source in cells():
        exec(compile(source, "notebook", "exec"), scope)
    web = ApiClient(http=httpx.Client(base_url=server), name="web")
    notebook: ApiClient = scope["client"]
    run_id = scope["run_id"]
    assert web.inspect(run_id) == notebook.inspect(run_id)
    branch = web.inspect(run_id)["branches"][0]
    assert branch["status"] == "delivered" and branch["rating"] == 4
    assert web.runs() == notebook.runs()
