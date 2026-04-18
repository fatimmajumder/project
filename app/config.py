from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "EvalOps"
    app_env: Literal["development", "test", "staging", "production"] = "development"
    database_url: str = Field(default="sqlite+aiosqlite:///./data/dev.db")
    redis_url: str = Field(default="redis://localhost:6379/0")
    artifacts_root: Path = Field(default=Path("./artifacts"))
    auto_create_schema: bool = False
    run_jobs_inline: bool = False
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    dashboard_poll_interval_ms: int = Field(default=2500, ge=500, le=60000)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("artifacts_root")
    @classmethod
    def resolve_artifacts_root(cls, value: Path) -> Path:
        return value.expanduser().resolve()

    @property
    def runtime_mode(self) -> str:
        return "inline" if self.run_jobs_inline else "worker"


@lru_cache
def get_settings() -> Settings:
    return Settings()
