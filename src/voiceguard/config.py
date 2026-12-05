from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "VoiceGuard"
    app_env: str = "development"
    log_level: str = "INFO"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://localhost:3000"

    # Default to SQLite for frictionless local runs; Docker/prod overrides to PostgreSQL.
    database_url: str = "sqlite:///./voiceguard.db"

    # Redis Streams configuration
    queue_backend: Literal["auto", "redis", "inline"] = "auto"
    redis_url: str = "redis://localhost:6379/0"
    redis_stream_key: str = "voiceguard:events"
    redis_consumer_group: str = "voiceguard-workers"

    # Detector configurations
    presidio_enabled: bool = True
    presidio_spacy_model: str = "en_core_web_sm"

    hf_enabled: bool = False
    hf_model_id: str = Field(
        default="unitary/toxic-bert",
        validation_alias=AliasChoices("HF_MODEL_ID", "HUGGINGFACE_MODEL"),
    )
    hf_api_token: str = Field(
        default="",
        repr=False,
        validation_alias=AliasChoices("HF_API_TOKEN", "HUGGINGFACE_TOKEN"),
    )
    hf_timeout_seconds: float = 5.0

    gemini_enabled: bool = False
    gemini_api_key: str = Field(default="", repr=False)
    gemini_model: str = "gemini-3.1-flash-lite-preview"
    gemini_timeout_seconds: float = 15.0

    auto_seed_demo: bool = True
    batch_max_workers: int = 4

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def masked_database_url(self) -> str:
        if "@" not in self.database_url:
            return self.database_url
        scheme_rest = self.database_url.split("://", 1)
        if len(scheme_rest) != 2:
            return "***"
        scheme, rest = scheme_rest
        creds, host = rest.split("@", 1)
        user = creds.split(":", 1)[0]
        return f"{scheme}://{user}:***@{host}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
