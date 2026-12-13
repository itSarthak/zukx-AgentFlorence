"""Each test gets its own database, copied from one migrated template."""

import os
import socket
import subprocess
import time
import uuid
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from agentflorence.storage.artifacts import FileArtifactStore
from agentflorence.storage.db import make_engine, make_sessions, migrate
from agentflorence.workflow.renderer_client import HttpRenderer
from tests.support.harness import ROOT, Harness, build_harness

ADMIN_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://agentflorence:agentflorence@127.0.0.1:55432/agentflorence",
)


def _admin(sql: str) -> None:
    engine = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        connection.execute(text(sql))
    engine.dispose()


def _url(name: str) -> str:
    return make_url(ADMIN_URL).set(database=name).render_as_string(hide_password=False)


@pytest.fixture(scope="session")
def template_database() -> Iterator[str]:
    # libpq ignores pytest-socket, so loopback is enforced here as well.
    assert make_url(ADMIN_URL).host == "127.0.0.1", "tests only use a loopback database"
    name = f"af_template_{uuid.uuid4().hex[:8]}"
    _admin(f'CREATE DATABASE "{name}"')
    migrate(_url(name))
    yield name
    _admin(f'DROP DATABASE "{name}" WITH (FORCE)')


@pytest.fixture
def database_url(template_database: str) -> Iterator[str]:
    name = f"af_test_{uuid.uuid4().hex[:10]}"
    _admin(f'CREATE DATABASE "{name}" TEMPLATE "{template_database}"')
    yield _url(name)
    _admin(f'DROP DATABASE "{name}" WITH (FORCE)')


@pytest.fixture
def sessions(database_url: str) -> Iterator[sessionmaker[Session]]:
    engine = make_engine(database_url)
    yield make_sessions(engine)
    engine.dispose()


@pytest.fixture
def artifacts(sessions: sessionmaker[Session], tmp_path: Path) -> FileArtifactStore:
    return FileArtifactStore(tmp_path / "artifacts", sessions)


@pytest.fixture
def app(database_url: str, tmp_path: Path) -> Iterator[Harness]:
    harness = build_harness(database_url, tmp_path)
    yield harness
    harness.services.close()


@pytest.fixture(scope="module")
def renderer_url() -> Iterator[str]:
    """The real renderer service on a free loopback port."""
    with socket.socket() as handle:
        handle.bind(("127.0.0.1", 0))
        port = int(handle.getsockname()[1])
    process = subprocess.Popen(
        ["node", "server.mjs"],
        cwd=ROOT / "renderer",
        env={"PATH": os.environ["PATH"], "HOME": str(Path.home()), "PORT": str(port)},
    )
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            httpx.get(f"{url}/health", timeout=1)
            break
        except httpx.HTTPError:
            time.sleep(0.2)
    yield url
    process.terminate()
    process.wait(timeout=10)


@pytest.fixture
def real(database_url: str, tmp_path: Path, renderer_url: str) -> Iterator[Harness]:
    harness = build_harness(database_url, tmp_path, renderer=HttpRenderer(renderer_url))
    yield harness
    harness.services.close()
