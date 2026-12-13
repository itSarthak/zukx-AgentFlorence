"""What the API may use. It never holds provider keys or the workflow (FR-042)."""

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from agentflorence.core.prompts import PromptLibrary
from agentflorence.core.settings import Settings
from agentflorence.observability.cost import PriceList
from agentflorence.providers.registry import Registry
from agentflorence.storage.artifacts import FileArtifactStore
from agentflorence.storage.db import make_engine, make_sessions


@dataclass
class ApiDeps:
    settings: Settings
    sessions: sessionmaker[Session]
    artifacts: FileArtifactStore
    registry: Registry
    prices: PriceList
    prompts: PromptLibrary

    @classmethod
    def build(cls, settings: Settings) -> "ApiDeps":
        sessions = make_sessions(make_engine(settings.database_url))
        config = Path(settings.config_dir)
        return cls(
            settings=settings,
            sessions=sessions,
            artifacts=FileArtifactStore(Path(settings.artifact_dir), sessions),
            registry=Registry.load(config / "models.yaml"),
            prices=PriceList.load(config / "prices.yaml"),
            prompts=PromptLibrary(Path(settings.prompts_dir)),
        )
