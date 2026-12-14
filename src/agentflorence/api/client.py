"""The typed client the notebook uses. It sends the same commands the web UI sends (FR-024)."""

import json
import time
from typing import Any

import httpx

CLIENT_HEADER = "X-AgentFlorence-Client"


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, correlation_id: str) -> None:
        super().__init__(f"{message} [{code}, correlation id {correlation_id}]")
        self.status = status
        self.code = code
        self.message = message
        self.correlation_id = correlation_id


class BaseClient:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000",
        http: httpx.Client | None = None,
        name: str = "notebook",
    ) -> None:
        self.name = name
        self._http = http or httpx.Client(base_url=base_url, timeout=30)

    def _request(self, method: str, path: str, **kw: Any) -> httpx.Response:
        headers = {CLIENT_HEADER: self.name, **kw.pop("headers", {})}
        if method != "GET" and "json" not in kw:
            kw["json"] = {}
        response = self._http.request(method, path, headers=headers, **kw)
        if response.status_code >= 400:
            try:
                body = response.json()
            except ValueError:
                body = {}
            raise ApiError(
                response.status_code,
                body.get("code", "http_error"),
                body.get("message", response.reason_phrase),
                body.get("correlation_id", ""),
            )
        return response

    def _json(self, method: str, path: str, **kw: Any) -> Any:
        return self._request(method, path, **kw).json()

    def health(self) -> dict[str, str]:
        result: dict[str, str] = self._json("GET", "/api/health")
        return result


class ApiClient(BaseClient):
    """One method per endpoint. It returns the API's JSON, so both clients show the same figures."""

    def config_schema(self) -> dict[str, Any]:
        result: dict[str, Any] = self._json("GET", "/api/config/schema")
        return result

    def models(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = self._json("GET", "/api/models")
        return result

    def themes(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = self._json("GET", "/api/themes")
        return result

    def preflight(self, config: dict[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = self._json("POST", "/api/preflight", json=config)
        return result

    def start(self, article: str, config: dict[str, Any]) -> dict[str, str]:
        body = {"article": article, "config": config}
        result: dict[str, str] = self._json("POST", "/api/runs", json=body)
        return result

    def runs(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = self._json("GET", "/api/runs")
        return result

    def trace(self, run_id: str) -> dict[str, Any]:
        result: dict[str, Any] = self._json("GET", f"/api/runs/{run_id}/trace")
        return result

    def export_run(self, run_id: str) -> dict[str, Any]:
        result: dict[str, Any] = self._json("GET", f"/api/runs/{run_id}/export.json")
        return result

    def export_history(self) -> str:
        return self._request("GET", "/api/history.csv").text

    def inspect(self, run_id: str) -> dict[str, Any]:
        result: dict[str, Any] = self._json("GET", f"/api/runs/{run_id}")
        return result

    def _decide(
        self, pause_id: str, input_hash: str, decision: str, edits: dict[str, Any]
    ) -> dict[str, str]:
        body = {
            "input_hash": input_hash,
            "decision": decision,
            "edits": {k: v for k, v in edits.items() if v is not None},
        }
        result: dict[str, str] = self._json("POST", f"/api/pauses/{pause_id}/decision", json=body)
        return result

    def pick(
        self, pause_id: str, input_hash: str, index: int | None = None, text: str | None = None
    ) -> dict[str, str]:
        return self._decide(pause_id, input_hash, "choose", {"index": index, "text": text})

    def approve(
        self,
        pause_id: str,
        input_hash: str,
        plan: dict[str, Any] | None = None,
        theme: str | None = None,
        voice: dict[str, Any] | None = None,
    ) -> dict[str, str]:
        edits = {"plan": plan, "theme": theme, "voice": voice}
        return self._decide(pause_id, input_hash, "approve", edits)

    def cancel(self, branch_id: str) -> dict[str, str]:
        result: dict[str, str] = self._json("POST", f"/api/branches/{branch_id}/cancel", json={})
        return result

    def resume(self, branch_id: str) -> dict[str, str]:
        result: dict[str, str] = self._json("POST", f"/api/branches/{branch_id}/resume", json={})
        return result

    def authorize_retry(self, call_id: str) -> dict[str, str]:
        result: dict[str, str] = self._json("POST", f"/api/calls/{call_id}/retry", json={})
        return result

    def graph(self) -> dict[str, Any]:
        result: dict[str, Any] = self._json("GET", "/api/graph")
        return result

    def live(self, branch_id: str) -> list[dict[str, Any]]:
        """Everything that has happened on one branch so far, oldest first."""
        path = f"/api/branches/{branch_id}/live"
        text = self._request("GET", path, params={"follow": "false"}).text
        return [item for item in self._parse_events(text) if item]

    def call(self, call_id: str) -> dict[str, Any]:
        """One call with its full input and output."""
        result: dict[str, Any] = self._json("GET", f"/api/calls/{call_id}")
        return result

    def rerun(self, branch_id: str, from_step: str) -> dict[str, str]:
        """A new branch from that step's checkpoint. It may make paid calls."""
        path = f"/api/branches/{branch_id}/rerun"
        result: dict[str, str] = self._json("POST", path, json={"from_step": from_step})
        return result

    def rate(self, branch_id: str, rating: int, note: str = "") -> dict[str, Any]:
        body = {"rating": rating, "note": note}
        result: dict[str, Any] = self._json("PUT", f"/api/branches/{branch_id}/rating", json=body)
        return result

    def artifact(self, digest: str) -> bytes:
        return self._request("GET", f"/api/artifacts/{digest}").content

    @staticmethod
    def _parse_events(lines: str) -> list[dict[str, Any]]:
        return [json.loads(line[6:]) for line in lines.splitlines() if line.startswith("data: ")]

    def events(self, run_id: str, after: int = 0) -> list[dict[str, Any]]:
        params = {"run": run_id, "after": after, "follow": "false"}
        return self._parse_events(self._request("GET", "/api/events", params=params).text)

    def wait_for(
        self, run_id: str, status: str, timeout: float = 900, *, stop_at: tuple[str, ...] = ()
    ) -> dict[str, Any]:
        """Return the run on the requested status or an explicitly selected interruption."""
        targets = (status, *stop_at)
        deadline = time.monotonic() + timeout
        seen = 0
        while True:
            run = self.inspect(run_id)
            if any(b["status"] in targets for b in run["branches"]):
                return run
            if time.monotonic() >= deadline:
                raise TimeoutError(f"no branch of run {run_id} reached {status!r}")
            params: dict[str, Any] = {"run": run_id, "after": seen}
            with self._http.stream(
                "GET", "/api/events", params=params, headers={CLIENT_HEADER: self.name}
            ) as response:
                for line in response.iter_lines():
                    if line.startswith("data: "):
                        event = json.loads(line[6:])
                        seen = event["id"]
                        if event["status"] in targets:
                            break
                    if time.monotonic() >= deadline:
                        break
