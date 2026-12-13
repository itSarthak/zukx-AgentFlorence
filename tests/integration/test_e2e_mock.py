"""A mock article becomes a real MP4 through the real renderer, both pauses and both clients."""

import json
import socket
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

from agentflorence.workflow.renderer_client import HttpRenderer
from tests.support.harness import ROOT, Harness, build_harness

pytestmark = [pytest.mark.integration, pytest.mark.e2e]


def free_port() -> int:
    with socket.socket() as handle:
        handle.bind(("127.0.0.1", 0))
        return int(handle.getsockname()[1])


@pytest.fixture(scope="module")
def renderer_url() -> Iterator[str]:
    port = free_port()
    process = subprocess.Popen(
        ["node", "server.mjs"],
        cwd=ROOT / "renderer",
        env={"PATH": __import__("os").environ["PATH"], "HOME": str(Path.home()), "PORT": str(port)},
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


def test_mock_article_to_mp4(real: Harness, tmp_path: Path) -> None:
    run = real.start()  # started from the notebook
    real.drain()
    pause = real.open_pause(run)
    real.web.pick(pause["id"], pause["input_hash"], index=0)  # finished from the web
    real.drain()
    pause = real.open_pause(run)
    real.web.approve(pause["id"], pause["input_hash"])
    real.drain()

    branch = real.client.inspect(run)["branches"][0]
    assert branch["status"] == "delivered", branch["stop_reason"]
    video = tmp_path / "video.mp4"
    video.write_bytes(real.client.artifact(branch["video"]["hash"]))
    probe = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video)]
        )
    )
    picture = next(s for s in probe["streams"] if s["codec_type"] == "video")
    assert (picture["width"], picture["height"], picture["codec_name"]) == (1080, 1920, "h264")
    assert 20 <= float(probe["format"]["duration"]) <= 30
    assert {s["step"] for s in branch["steps"]} >= {"angles", "plan", "narration", "render"}
    assert real.web.inspect(run) == real.client.inspect(run)
