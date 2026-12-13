from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agentflorence.api.app import create_app

pytestmark = pytest.mark.integration

GOOD = {"X-AgentFlorence-Client": "web", "Content-Type": "application/json"}


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    app = create_app(ui_dir=tmp_path / "no-ui")

    @app.post("/api/_echo")
    def echo() -> dict[str, str]:
        return {"ok": "yes"}

    return TestClient(app, base_url="http://localhost:8000")


def post(client: TestClient, headers: dict[str, str]) -> int:
    return client.post("/api/_echo", content=b"{}", headers=headers).status_code


def test_well_formed_change_is_accepted(client: TestClient) -> None:
    assert post(client, GOOD) == 200
    assert post(client, {**GOOD, "Origin": "http://localhost:8000"}) == 200


@pytest.mark.parametrize("host", ["localhost:8000", "127.0.0.1:8000", "api:8000"])
def test_listed_hosts(client: TestClient, host: str) -> None:
    assert client.get("/api/health", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize("host", ["evil.test", "localhost:9999", "127.0.0.1.evil.test:8000"])
def test_unknown_host_is_refused(client: TestClient, host: str) -> None:
    assert client.get("/api/health", headers={"Host": host}).status_code == 403
    assert post(client, {**GOOD, "Host": host}) == 403


@pytest.mark.parametrize("origin", ["http://evil.test", "null", "http://127.0.0.1:8000"])
def test_foreign_origin_is_refused(client: TestClient, origin: str) -> None:
    assert post(client, {**GOOD, "Origin": origin}) == 403


def test_missing_header_and_non_json_bodies_are_refused(client: TestClient) -> None:
    assert post(client, {"Content-Type": "application/json"}) == 403
    assert post(client, {"X-AgentFlorence-Client": "web"}) == 403
    assert post(client, {**GOOD, "Content-Type": "text/plain"}) == 403


def test_no_cors_headers_and_errors_have_the_contract_shape(client: TestClient) -> None:
    response = client.options(
        "/api/_echo",
        headers={"Origin": "http://evil.test", "Access-Control-Request-Method": "POST"},
    )
    assert not [h for h in response.headers if h.lower().startswith("access-control-")]
    refused = client.post("/api/_echo", headers={"Host": "evil.test"})
    assert set(refused.json()) == {"code", "message", "correlation_id"}
