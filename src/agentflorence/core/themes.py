"""Themes are versioned by the content of their files."""

import hashlib
from pathlib import Path


def list_themes(root: Path) -> dict[str, str]:
    """Theme name to version."""
    themes = {}
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        digest = hashlib.sha256()
        for file in sorted(f for f in folder.rglob("*") if f.is_file()):
            digest.update(file.relative_to(folder).as_posix().encode() + b"\0")
            digest.update(hashlib.sha256(file.read_bytes()).digest())
        themes[folder.name] = digest.hexdigest()[:12]
    return themes
