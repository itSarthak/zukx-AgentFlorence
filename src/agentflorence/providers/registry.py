"""config/models.yaml: a new compatible model needs an entry, not code (FR-019)."""

import hashlib
from collections.abc import Callable
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

from agentflorence.core.errors import InvalidInputError
from agentflorence.providers.base import Capabilities, LLMProvider

CLAUDE_FALLBACKS = {
    "claude-opus-5-5": ("claude-opus-5", "claude-opus-4-8"),
    "claude-sonnet-5-5": ("claude-sonnet-5",),
}

PROVIDER_KEYS = {
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "openai_compat": "OPENAI_COMPAT_API_KEY",
}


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
    def key_name(self) -> str | None:
        return self.api_key_env or PROVIDER_KEYS.get(self.provider)

    @property
    def price_refs(self) -> tuple[str, ...]:
        fallbacks = (
            CLAUDE_FALLBACKS.get(self.vendor_model, ()) if self.provider == "anthropic" else ()
        )
        return (self.price_ref, *(f"anthropic/{model}" for model in fallbacks))

    @property
    def vendor_model(self) -> str:
        return self.api_model or self.id


class Registry:
    def __init__(
        self,
        entries: list[ModelEntry],
        reviewer: str,
        digest: str,
        mock_reviewer: str | None = None,
    ) -> None:
        self.entries = {e.id: e for e in entries}
        self.reviewer = reviewer
        self.mock_reviewer = mock_reviewer
        self.digest = digest
        if len(self.entries) != len(entries):
            raise ValueError("model ids in models.yaml must be unique")
        if reviewer not in self.entries or (mock_reviewer and mock_reviewer not in self.entries):
            raise ValueError("the reviewer must be a registered model")

    @classmethod
    def load(cls, path: Path) -> "Registry":
        text = path.read_bytes()
        data = yaml.safe_load(text)
        entries = [ModelEntry.model_validate(m) for m in data["models"]]
        return cls(
            entries,
            data["reviewer"],
            hashlib.sha256(text).hexdigest()[:12],
            data.get("mock_reviewer"),
        )

    def reviewer_for(self, mode: str) -> str:
        # A fake-only test registry can still supply its own fixed reviewer.
        if mode == "mock" and self.entry(self.reviewer).provider != "fake" and self.mock_reviewer:
            return self.mock_reviewer
        return self.reviewer

    def entry(self, model: str) -> ModelEntry:
        if model not in self.entries:
            raise InvalidInputError(f"unknown model {model!r}")
        return self.entries[model]


class Providers:
    """Build an adapter only when dispatch selects its provider or model."""

    def __init__(
        self,
        registry: Registry,
        factories: dict[str, Callable[[], LLMProvider]],
        model_factories: dict[str, Callable[[], LLMProvider]] | None = None,
    ) -> None:
        self.registry = registry
        self._factories = factories
        self._model_factories = model_factories or {}
        self._built: dict[str, LLMProvider] = {}
        self._models: dict[str, LLMProvider] = {}

    def override(self, name: str, provider: LLMProvider) -> None:
        self._built[name] = provider

    def for_model(self, model: str) -> LLMProvider:
        name = self.registry.entry(model).provider
        if name in self._built:
            return self._built[name]
        if model in self._model_factories:
            if model not in self._models:
                self._models[model] = self._model_factories[model]()
            return self._models[model]
        if name not in self._factories:
            raise InvalidInputError(f"no adapter available for {model!r}")
        self._built[name] = self._factories[name]()
        return self._built[name]
