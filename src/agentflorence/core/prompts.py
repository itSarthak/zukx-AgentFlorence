"""Versioned prompts. Untrusted text enters only inside a named data block (FR-041)."""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from string import Template

from agentflorence.core.run_config import StepName, StepPrompt

_TAGS = "article|angle|plan|findings|search_results|additions|files"


def data_block(tag: str, text: str) -> str:
    # Escaping closing tags keeps the text from ending its own block and posing as instructions.
    safe = re.sub(rf"</(?=\s*(?:{_TAGS})\b)", r"<\\/", text, flags=re.IGNORECASE)
    return f"<{tag}>\n{safe}\n</{tag}>"


@dataclass(frozen=True)
class Prompt:
    version: str
    sections: dict[str, str]

    @property
    def system(self) -> str:
        return self.sections["system"]

    def user(self, section: str = "user", **values: str) -> str:
        return Template(self.sections[section]).substitute(values).strip()


class PromptLibrary:
    def __init__(self, root: Path) -> None:
        self.root = root

    def load(
        self,
        step: str,
        override: StepPrompt | None = None,
        *,
        recorded_version: str | None = None,
    ) -> Prompt:
        files = sorted(self.root.glob(f"{step}/v*.md"), key=lambda p: int(p.stem[1:]))
        if recorded_version:
            label = recorded_version.split("+", 1)[0]
            files = [file for file in files if f"{step}@{file.stem}" == label]
        if not files:
            raise FileNotFoundError(f"no prompt for step {step!r}")
        text = files[-1].read_text(encoding="utf-8")
        parts = re.split(r"^## (\w+)\s*$", text, flags=re.MULTILINE)
        sections = {parts[i]: parts[i + 1].strip() for i in range(1, len(parts), 2)}
        version = f"{step}@{files[-1].stem}+{hashlib.sha256(text.encode()).hexdigest()[:8]}"
        if override and (override.system or override.user):
            sections |= {k: v for k, v in override.model_dump().items() if v}
            custom = hashlib.sha256(override.model_dump_json().encode()).hexdigest()[:8]
            version += f"+custom-{custom}"
        if recorded_version and recorded_version != version:
            raise ValueError(f"the recorded prompt version {recorded_version} has changed")
        return Prompt(version, sections)

    def versions(self, overrides: dict[StepName, StepPrompt]) -> dict[str, str]:
        steps = sorted(p.name for p in self.root.iterdir() if p.is_dir())
        by_name = {str(k): v for k, v in overrides.items()}
        return {step: self.load(step, by_name.get(step)).version for step in steps}
