"""What the writer and reviewer are told about a theme: its tokens, components and checklist."""

from pathlib import Path


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def writer_context(themes_root: Path, theme: str) -> str:
    folder = themes_root / theme
    context = [
        _read(folder / "tokens" / "tokens.json"),
        _read(folder / "references" / "layout.md"),
        _read(folder / "references" / "components.md"),
        checklist(themes_root, theme),
    ]
    return "\n\n".join(filter(None, context))


def checklist(themes_root: Path, theme: str) -> str:
    return _read(themes_root / theme / "references" / "qa-checklist.md")
