"""Talks to the renderer over HTTP. Hashes are verified both ways; there is no shared volume."""

import hashlib
import time
from typing import Any

import httpx

from agentflorence.core.errors import AgentFlorenceError, CorruptArtifactError
from agentflorence.observability.paid_call import bound_timeout


class RendererUnavailableError(AgentFlorenceError):
    code = "renderer_unavailable"


class RendererJobError(AgentFlorenceError):
    code = "render_failed"


class HttpRenderer:
    def __init__(self, url: str, retries: int = 3, pause_s: float = 1.0) -> None:
        self._http = httpx.Client(base_url=url, timeout=60)
        self._retries = retries
        self._pause_s = pause_s

    def _send(
        self, method: str, path: str, *, deadline: float = float("inf"), **kw: Any
    ) -> httpx.Response:
        # Rendering costs nothing, so an unreachable renderer is retried before giving up.
        for attempt in range(self._retries):
            timeout = bound_timeout(min(60.0, deadline - time.monotonic()))
            if timeout <= 0:
                raise RendererJobError("the render job passed its deadline")
            try:
                response = self._http.request(method, path, timeout=timeout, **kw)
                response.raise_for_status()
                return response
            except httpx.TransportError as error:
                if attempt == self._retries - 1:
                    raise RendererUnavailableError(
                        f"the renderer is unavailable ({type(error).__name__})"
                    ) from error
                time.sleep(
                    max(
                        0,
                        bound_timeout(min(self._pause_s * 2**attempt, deadline - time.monotonic())),
                    )
                )
            except httpx.HTTPStatusError as error:
                raise RendererJobError(
                    f"the renderer refused the request: {error.response.text[:300]}"
                ) from error
        raise AssertionError("unreachable")

    def upload(self, data: bytes) -> str:
        digest = hashlib.sha256(data).hexdigest()
        self._send("PUT", f"/blobs/{digest}", content=data)
        return digest

    def run_job(self, manifest: dict[str, Any], deadline_s: float) -> dict[str, Any]:
        deadline = time.monotonic() + deadline_s
        job_id = self._send("POST", "/jobs", deadline=deadline, json=manifest).json()["id"]
        while time.monotonic() < deadline:
            job: dict[str, Any] = self._send("GET", f"/jobs/{job_id}", deadline=deadline).json()
            if job["status"] == "done":
                return job
            if job["status"] == "failed":
                return {**job, "report": {"passed": False, "gates": []}, "artifacts": {}}
            time.sleep(max(0, min(0.2, deadline - time.monotonic())))
        raise RendererJobError("the render job passed its deadline")

    def fetch(self, digest: str) -> bytes:
        data = self._send("GET", f"/blobs/{digest}").content
        if hashlib.sha256(data).hexdigest() != digest:
            raise CorruptArtifactError("the renderer returned bytes that do not match their hash")
        return data
