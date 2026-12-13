"""Everything the worker's nodes use, built once from settings."""

import os
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from agentflorence.audio.base import Transcriber, TTSProvider
from agentflorence.audio.fake import FakeTranscriber, FakeTTS
from agentflorence.core.errors import InvalidInputError
from agentflorence.core.ports import Renderer
from agentflorence.core.prompts import PromptLibrary
from agentflorence.core.run_config import VoiceSettings
from agentflorence.core.settings import Settings
from agentflorence.core.voice import VOICES, voice_model, voice_problems
from agentflorence.observability.cost import PriceList
from agentflorence.observability.logging import register_secrets
from agentflorence.observability.paid_call import PaidCaller
from agentflorence.observability.spans import Spans
from agentflorence.providers.base import LLMProvider
from agentflorence.providers.fake import FakeLLM
from agentflorence.providers.registry import PROVIDER_KEYS, ModelEntry, Providers, Registry
from agentflorence.storage.artifacts import FileArtifactStore
from agentflorence.storage.db import make_engine, make_sessions
from agentflorence.workflow.graph import checkpointer
from agentflorence.workflow.renderer_client import HttpRenderer


@dataclass
class Services:
    settings: Settings
    engine: Engine
    sessions: sessionmaker[Session]
    artifacts: FileArtifactStore
    prices: PriceList
    registry: Registry
    providers: Providers
    paid: PaidCaller
    spans: Spans
    renderer: Renderer
    prompts: PromptLibrary
    saver: Any
    tts: dict[str, TTSProvider] = field(default_factory=dict)
    transcribers: dict[str, Transcriber] = field(default_factory=dict)
    keys: dict[str, str] = field(default_factory=dict, repr=False)
    _saver_context: AbstractContextManager[Any] | None = None

    def speech_provider(self, voice: VoiceSettings) -> TTSProvider:
        if voice.provider in self.tts:
            return self.tts[voice.provider]
        model = voice_model(voice)
        cache_key = f"{voice.provider}/{model}"
        if cache_key not in self.tts:
            key = self._voice_key(voice)
            if voice.provider == "sarvam":
                from agentflorence.audio.sarvam import SarvamTTS

                self.tts[cache_key] = SarvamTTS(self.prices, key, model=model)
            else:
                from agentflorence.audio.elevenlabs import ElevenLabsTTS

                self.tts[cache_key] = ElevenLabsTTS(self.prices, key, model=model)
        return self.tts[cache_key]

    def transcription_provider(self, voice: VoiceSettings) -> Transcriber:
        if voice.provider not in self.transcribers:
            key = self._voice_key(voice)
            if voice.provider == "sarvam":
                from agentflorence.audio.sarvam import SarvamTranscriber

                self.transcribers[voice.provider] = SarvamTranscriber(self.prices, key)
            else:
                from agentflorence.audio.elevenlabs import ElevenLabsTranscriber

                self.transcribers[voice.provider] = ElevenLabsTranscriber(self.prices, key)
        return self.transcribers[voice.provider]

    def _voice_key(self, voice: VoiceSettings) -> str:
        problems = voice_problems(voice)
        if problems:
            raise InvalidInputError("; ".join(problems))
        name = VOICES[voice.provider].key
        if self.settings.provider_mode != "live" or not name or not self.keys.get(name):
            raise InvalidInputError(f"{voice.provider} requires live mode and {name}")
        return self.keys[name]

    def close(self) -> None:
        if self._saver_context is not None:
            self._saver_context.__exit__(None, None, None)
            self._saver_context = None
        self.engine.dispose()


def fx_rates(settings: Settings) -> dict[str, Decimal]:
    return {"INR": settings.inr_per_usd} if settings.inr_per_usd else {}


def provider_keys(registry: Registry) -> dict[str, str]:
    names = {entry.key_name for entry in registry.entries.values()}
    names.update(option.key for option in VOICES.values())
    names.add("TAVILY_API_KEY")
    return {name: os.environ.get(name, "").strip() for name in names if name}


def model_providers(
    settings: Settings,
    prices: PriceList,
    registry: Registry,
    keys: dict[str, str],
) -> Providers:
    def build(entry: ModelEntry) -> LLMProvider:
        key = keys.get(entry.key_name or "")
        if not key:
            raise InvalidInputError(f"the worker has no {entry.key_name} for {entry.id}")
        if entry.provider == "anthropic":
            from agentflorence.providers.anthropic import AnthropicLLM

            return AnthropicLLM(prices, registry, key)
        if entry.provider == "gemini":
            from agentflorence.providers.gemini import GeminiLLM

            return GeminiLLM(prices, registry, key)
        # Compatible SDKs bind every entry passed to their constructor. Restrict the registry
        # to the selected model so unrelated endpoints and credentials stay untouched.
        selected = Registry([entry], entry.id, registry.digest)
        if entry.provider == "deepseek":
            from agentflorence.providers.deepseek import DeepSeekLLM

            return DeepSeekLLM(prices, selected, key)
        from agentflorence.providers.openai_compat import OpenAICompatLLM

        return OpenAICompatLLM(prices, selected, {entry.id: key})

    model_factories: dict[str, Callable[[], LLMProvider]] = {
        entry.id: partial(build, entry)
        for entry in registry.entries.values()
        if settings.provider_mode == "live" and entry.provider in PROVIDER_KEYS
    }
    return Providers(registry, {"fake": lambda: FakeLLM(prices, registry)}, model_factories)


def build_services(settings: Settings, renderer: Renderer | None = None) -> Services:
    engine = make_engine(settings.database_url)
    sessions = make_sessions(engine)
    artifacts = FileArtifactStore(Path(settings.artifact_dir), sessions)
    config = Path(settings.config_dir)
    prices = PriceList.load(config / "prices.yaml")
    registry = Registry.load(config / "models.yaml")
    keys = provider_keys(registry)
    secrets = (settings.postgres_password, settings.jupyter_token)
    register_secrets([*keys.values(), *(secret.get_secret_value() for secret in secrets)])
    context = checkpointer(settings.database_url, sessions)
    return Services(
        settings=settings,
        engine=engine,
        sessions=sessions,
        artifacts=artifacts,
        prices=prices,
        registry=registry,
        providers=model_providers(settings, prices, registry, keys),
        paid=PaidCaller(sessions, artifacts, prices, fx_rates(settings)),
        spans=Spans(sessions),
        renderer=renderer or HttpRenderer(settings.renderer_url),
        prompts=PromptLibrary(Path(settings.prompts_dir)),
        saver=context.__enter__(),
        tts={"fake": FakeTTS()},
        transcribers={"fake": FakeTranscriber()},
        keys=keys,
        _saver_context=context,
    )
