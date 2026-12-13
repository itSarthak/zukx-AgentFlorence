"""Talks to the renderer over HTTP. Hashes are verified both ways; there is no shared volume."""

import hashlib
import time
from typing import Any

import httpx

from agentflorence.core.errors import AgentFlorenceError, CorruptArtifactError


class RendererUnavailableError(AgentFlorenceError):
    code = "renderer_unavailable"


class RendererJobError(AgentFlorenceError):
    code = "render_failed"


class HttpRenderer:
    def __init__(self, url: str, retries: int = 3, pause_s: float = 1.0) -> None:
        self._http = httpx.Client(base_url=url, timeout=60)
        self._retries = retries
        self._pause_s = pause_s

    def _send(self, method: str, path: str, **kw: Any) -> httpx.Response:
        # Rendering costs nothing, so an unreachable renderer is retried before giving up.
        for attempt in range(self._retries):
            try:
                response = self._http.request(method, path, **kw)
                response.raise_for_status()
                return response
            except httpx.TransportError as error:
                if attempt == self._retries - 1:
                    raise RendererUnavailableError(
                        f"the renderer is unavailable ({type(error).__name__})"
                    ) from error
                time.sleep(self._pause_s * 2**attempt)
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
        job_id = self._send("POST", "/jobs", json=manifest).json()["id"]
        deadline = time.monotonic() + deadline_s
        while time.monotonic() < deadline:
            job: dict[str, Any] = self._send("GET", f"/jobs/{job_id}").json()
            if job["status"] == "done":
                return job
            if job["status"] == "failed":
                return {**job, "report": {"passed": False, "gates": []}, "artifacts": {}}
            time.sleep(0.2)
        raise RendererJobError("the render job passed its deadline")

    def fetch(self, digest: str) -> bytes:
        data = self._send("GET", f"/blobs/{digest}").content
        if hashlib.sha256(data).hexdigest() != digest:
            raise CorruptArtifactError("the renderer returned bytes that do not match their hash")
        return data
