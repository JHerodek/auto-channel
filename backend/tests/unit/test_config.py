from pathlib import Path

import pytest

from autochannel.config import Settings, data_paths, ensure_dirs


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


def test_data_dir_derives_database_and_storage(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("STORAGE_ROOT", raising=False)
    monkeypatch.setenv("AUTOCHANNEL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.chdir(tmp_path)

    paths = data_paths(Settings())

    assert paths.db == tmp_path / "data" / "autochannel.db"
    assert paths.storage == tmp_path / "data" / "storage"
    assert paths.logs == tmp_path / "logs"
    assert paths.backups == tmp_path / "backups"


def test_explicit_database_url_wins_over_data_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("AUTOCHANNEL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite:///outro.db")

    assert Settings().database_url == "sqlite+aiosqlite:///outro.db"


def test_ensure_dirs_creates_all_folders(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("AUTOCHANNEL_DATA_DIR", str(tmp_path / "data"))
    paths = data_paths(Settings())

    ensure_dirs(paths)
    ensure_dirs(paths)  # idempotente

    for folder in (paths.storage, paths.backups, paths.exports, paths.cache, paths.logs):
        assert folder.is_dir()
