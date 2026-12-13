"""No accounts, so these checks are what stops another web page from starting paid runs."""

import json
import uuid

from starlette.types import ASGIApp, Receive, Scope, Send

ALLOWED_HOSTS = frozenset({"localhost:8000", "127.0.0.1:8000", "api:8000"})
CLIENT_HEADER = "x-agentflorence-client"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def _problem(method: str, headers: dict[str, str]) -> str | None:
    host = headers.get("host", "")
    if host not in ALLOWED_HOSTS:
        return "unknown host"
    if method in SAFE_METHODS:
        return None
    if not headers.get(CLIENT_HEADER):
        return "missing X-AgentFlorence-Client header"
    if headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        return "changes must be sent as application/json"
    origin = headers.get("origin")
    if origin is not None and origin != f"http://{host}":
        return "foreign origin"
    return None


class LocalOnly:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        problem = _problem(scope["method"], headers)
        if problem is None:
            await self.app(scope, receive, send)
            return
        body = json.dumps(
            {"code": "forbidden", "message": problem, "correlation_id": uuid.uuid4().hex}
        ).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 403,
                "headers": [(b"content-type", b"application/json")],
            }
        )
        await send({"type": "http.response.body", "body": body})
