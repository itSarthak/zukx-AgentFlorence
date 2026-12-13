"""The typed client the notebook uses. It sends the same commands the web UI sends (FR-024)."""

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
