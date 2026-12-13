"""A contract that never fails proves nothing, so each rule is broken on purpose."""

import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "src" / "agentflorence"


@contextmanager
def planted(package: str, line: str) -> Iterator[None]:
    path = PACKAGE / package / "_planted_violation.py"
    path.write_text(line + "\n", encoding="utf-8")
    try:
        yield
    finally:
        path.unlink()


def lint_imports() -> int:
    return subprocess.run(
        [str(Path(sys.executable).parent / "lint-imports"), "--no-cache"],
        cwd=ROOT,
        capture_output=True,
        check=False,
    ).returncode


def test_clean_tree_passes() -> None:
    assert lint_imports() == 0


@pytest.mark.parametrize(
    ("package", "line"),
    [
        ("core", "import agentflorence.storage"),
        ("agents", "import anthropic"),
        ("workflow", "import openai"),
        ("agents", "from google import genai"),
        ("providers", "import agentflorence.workflow"),
        ("audio", "import agentflorence.api"),
        ("api", "import agentflorence.workflow"),
        ("api", "import agentflorence.agents"),
        ("providers", "import elevenlabs"),
        ("workflow", "import sarvamai"),
    ],
)
def test_violation_fails(package: str, line: str) -> None:
    with planted(package, line):
        assert lint_imports() != 0
