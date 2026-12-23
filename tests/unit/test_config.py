import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from support_agent.config import PROJECT_ROOT, Settings


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove any SUPPORT_AGENT_* variables so tests don't depend on your shell."""
    for key in list(os.environ):
        if key.startswith("SUPPORT_AGENT_"):
            monkeypatch.delenv(key)


def test_defaults() -> None:
    settings = Settings(_env_file=None)
    assert settings.agent_model == "qwen2.5:7b-instruct"
    assert settings.ollama_base_url == "http://localhost:11434"
    assert settings.agent_temperature == 0.0
    assert settings.log_level == "INFO"


def test_environment_variable_overrides_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPPORT_AGENT_AGENT_MODEL", "llama3.2:3b")
    settings = Settings(_env_file=None)
    assert settings.agent_model == "llama3.2:3b"


def test_relative_db_path_is_anchored_at_project_root() -> None:
    settings = Settings(_env_file=None)
    assert settings.resolved_db_path == PROJECT_ROOT / "data" / "support.db"


def test_absolute_db_path_is_kept(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("SUPPORT_AGENT_DB_PATH", str(tmp_path / "x.db"))
    settings = Settings(_env_file=None)
    assert settings.resolved_db_path == tmp_path / "x.db"


def test_log_level_is_case_insensitive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPPORT_AGENT_LOG_LEVEL", "debug")
    assert Settings(_env_file=None).log_level == "DEBUG"


def test_invalid_log_level_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPPORT_AGENT_LOG_LEVEL", "LOUD")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
