"""Everything the worker's nodes use, built once from settings."""

from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from agentflorence.audio.base import Transcriber, TTSProvider
from agentflorence.audio.fake import FakeTranscriber, FakeTTS
from agentflorence.core.ports import Renderer
from agentflorence.core.prompts import PromptLibrary
from agentflorence.core.settings import Settings
from agentflorence.observability.cost import PriceList
from agentflorence.observability.logging import register_secrets
from agentflorence.observability.paid_call import PaidCaller
from agentflorence.observability.spans import Spans
from agentflorence.providers.fake import FakeLLM
from agentflorence.providers.registry import Providers, Registry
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
    _saver_context: AbstractContextManager[Any] | None = None

    def close(self) -> None:
        if self._saver_context is not None:
            self._saver_context.__exit__(None, None, None)
            self._saver_context = None
        self.engine.dispose()


def fx_rates(settings: Settings) -> dict[str, Decimal]:
    return {"INR": settings.inr_per_usd} if settings.inr_per_usd else {}


def secret_values(settings: Settings) -> list[str]:
    return [
        value.get_secret_value()
        for name in type(settings).model_fields
        if name.endswith(("_key", "_token", "_password"))
        and (value := getattr(settings, name)).get_secret_value()
    ]


def build_services(settings: Settings, renderer: Renderer | None = None) -> Services:
    register_secrets(secret_values(settings))
    engine = make_engine(settings.database_url)
    sessions = make_sessions(engine)
    artifacts = FileArtifactStore(Path(settings.artifact_dir), sessions)
    config = Path(settings.config_dir)
    prices = PriceList.load(config / "prices.yaml")
    registry = Registry.load(config / "models.yaml")
    context = checkpointer(settings.database_url, sessions)
    return Services(
        settings=settings,
        engine=engine,
        sessions=sessions,
        artifacts=artifacts,
        prices=prices,
        registry=registry,
        providers=Providers(registry, {"fake": lambda: FakeLLM(prices, registry)}),
        paid=PaidCaller(sessions, artifacts, prices, fx_rates(settings)),
        spans=Spans(sessions),
        renderer=renderer or HttpRenderer(settings.renderer_url),
        prompts=PromptLibrary(Path(settings.prompts_dir)),
        saver=context.__enter__(),
        tts={"fake": FakeTTS()},
        transcribers={"fake": FakeTranscriber()},
        _saver_context=context,
    )
