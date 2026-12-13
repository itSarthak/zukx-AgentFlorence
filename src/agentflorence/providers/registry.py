"""config/models.yaml: a new compatible model needs an entry, not code (FR-019)."""

import hashlib
from collections.abc import Callable
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

from agentflorence.core.errors import InvalidInputError
from agentflorence.providers.base import Capabilities, LLMProvider


class ModelEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    provider: str
    api_model: str | None = None
    endpoint: str | None = None
    api_key_env: str | None = None
    capabilities: Capabilities
    max_output_tokens: int
    context_tokens: int
    output_contract: str = "json_schema"
    price_ref: str

    @property
    def vendor_model(self) -> str:
        return self.api_model or self.id


class Registry:
    def __init__(self, entries: list[ModelEntry], reviewer: str, digest: str) -> None:
        self.entries = {e.id: e for e in entries}
        self.reviewer = reviewer
        self.digest = digest
        if len(self.entries) != len(entries):
            raise ValueError("model ids in models.yaml must be unique")
        if reviewer not in self.entries:
            raise ValueError("the reviewer must be a registered model")

    @classmethod
    def load(cls, path: Path) -> "Registry":
        text = path.read_bytes()
        data = yaml.safe_load(text)
        entries = [ModelEntry.model_validate(m) for m in data["models"]]
        return cls(entries, data["reviewer"], hashlib.sha256(text).hexdigest()[:12])

    def entry(self, model: str) -> ModelEntry:
        if model not in self.entries:
            raise InvalidInputError(f"unknown model {model!r}")
        return self.entries[model]


class Providers:
    """One adapter per provider name, built on first use so unused SDKs are never imported."""

    def __init__(self, registry: Registry, factories: dict[str, Callable[[], LLMProvider]]) -> None:
        self.registry = registry
        self._factories = factories
        self._built: dict[str, LLMProvider] = {}

    def override(self, name: str, provider: LLMProvider) -> None:
        self._built[name] = provider

    def for_model(self, model: str) -> LLMProvider:
        name = self.registry.entry(model).provider
        if name not in self._built:
            if name not in self._factories:
                raise InvalidInputError(f"no adapter for provider {name!r}")
            self._built[name] = self._factories[name]()
        return self._built[name]
