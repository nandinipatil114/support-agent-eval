"""Central configuration, loaded from environment variables and an optional .env file.

Precedence (highest first): constructor arguments, environment variables,
the .env file, then the defaults below.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# src/support_agent/config.py -> parents[2] is the repository root.
# This assumes an editable install, which is how we run the project.
PROJECT_ROOT = Path(__file__).resolve().parents[2]

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class Settings(BaseSettings):
    """All tunable settings. Environment variables use the SUPPORT_AGENT_ prefix."""

    model_config = SettingsConfigDict(
        env_prefix="SUPPORT_AGENT_",
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LLM backend (local Ollama only)
    ollama_base_url: str = "http://localhost:11434"
    agent_model: str = "qwen2.5:7b-instruct"
    customer_model: str = "qwen2.5:7b-instruct"
    agent_temperature: float = 0.0
    customer_temperature: float = 0.7

    # Storage
    db_path: Path = Path("data/support.db")

    # Logging
    log_level: LogLevel = "INFO"

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalise_log_level(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value

    @property
    def resolved_db_path(self) -> Path:
        """Absolute database path. Relative paths are anchored at the repo root."""
        if self.db_path.is_absolute():
            return self.db_path
        return PROJECT_ROOT / self.db_path


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, built once."""
    return Settings()
