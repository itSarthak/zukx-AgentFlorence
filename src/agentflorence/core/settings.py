"""Environment settings. Keys are read here and nowhere else, so they have one way in (FR-042)."""

from decimal import Decimal
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    provider_mode: Literal["mock", "live"] = "mock"
    database_url: str = (
        "postgresql+psycopg://agentflorence:agentflorence@127.0.0.1:55432/agentflorence"
    )
    artifact_dir: str = "data/artifacts"
    renderer_url: str = "http://127.0.0.1:8100"
    config_dir: str = "config"
    prompts_dir: str = "prompts"
    themes_dir: str = "themes"
    ui_dir: str = "ui/dist"
    api_url: str = "http://127.0.0.1:8000"
    mlflow_url: str = ""
    postgres_password: SecretStr = SecretStr("")
    jupyter_token: SecretStr = SecretStr("")

    anthropic_api_key: SecretStr = SecretStr("")
    gemini_api_key: SecretStr = SecretStr("")
    deepseek_api_key: SecretStr = SecretStr("")
    openai_compat_api_key: SecretStr = SecretStr("")
    sarvam_api_key: SecretStr = SecretStr("")
    elevenlabs_api_key: SecretStr = SecretStr("")
    tavily_api_key: SecretStr = SecretStr("")

    inr_per_usd: Decimal | None = None

    default_max_cost_usd: Decimal = Field(default=Decimal("5"), gt=0)
    default_max_turns: int = Field(default=40, gt=0)
    default_max_minutes: int = Field(default=30, gt=0)
    default_review_rounds: int = Field(default=2, ge=0)
    default_gate_retries: int = Field(default=3, ge=0)

    @field_validator("inr_per_usd", mode="before")
    @classmethod
    def _empty_is_unset(cls, value: object) -> object:
        # An empty line in .env means "no rate", which must stay unknown rather than zero.
        return None if value == "" else value
