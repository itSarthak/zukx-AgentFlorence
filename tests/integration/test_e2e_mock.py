"""A mock article becomes a real MP4 through the real renderer, both pauses and both clients."""

import json
import subprocess
from pathlib import Path

import pytest

from tests.support.harness import Harness

pytestmark = [pytest.mark.integration, pytest.mark.e2e]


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
