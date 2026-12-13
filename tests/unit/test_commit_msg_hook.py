import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / ".githooks" / "commit-msg"


def run_hook(tmp_path: Path, message: str) -> int:
    path = tmp_path / "MSG"
    path.write_text(message, encoding="utf-8")
    return subprocess.run([str(HOOK), str(path)], capture_output=True, check=False).returncode


@pytest.mark.parametrize(
    "message",
    [
        "feat: add ledger\n\nCo-Authored-By: Someone <a@example.com>\n",
        "feat: add ledger\n\nco-authored-by: Bot <b@example.com>\n",
        "feat: add ledger\n\nGenerated with Claude Code\n",
        "feat: add ledger\n\n\U0001f916 Generated with [Codex](https://example.com)\n",
        "feat: add ledger\n\nWritten by ChatGPT\n",
        "feat: add ledger\n\nAuthor: Claude <noreply@anthropic.com>\n",
        "feat: add ledger\n\nSigned-off-by: Gemini <x@example.com>\n",
        "added some stuff\n",
        "",
    ],
)
def test_rejects(tmp_path: Path, message: str) -> None:
    assert run_hook(tmp_path, message) != 0


@pytest.mark.parametrize(
    "message",
    [
        "feat: add call ledger\n",
        "fix(api)!: refuse a foreign origin\n\nThe header check ran too late.\n",
        "feat: add Claude and Gemini adapters\n\nBoth replay continuation blocks.\n",
        "chore: set up tooling\n\n# Co-Authored-By: in a git comment line is stripped\n",
    ],
)
def test_accepts(tmp_path: Path, message: str) -> None:
    assert run_hook(tmp_path, message) == 0
