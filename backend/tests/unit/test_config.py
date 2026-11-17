from pathlib import Path

import pytest

from autochannel.config import Settings


def test_database_url_is_read_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite:///x.db")

    settings = Settings()

    assert settings.database_url == "sqlite+aiosqlite:///x.db"


def test_database_url_has_default_without_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.chdir(tmp_path)  # sem .env no diretório de trabalho

    settings = Settings()

    assert settings.database_url == "sqlite+aiosqlite:///./data/autochannel.db"
