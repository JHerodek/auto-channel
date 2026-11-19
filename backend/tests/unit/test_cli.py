import sqlite3
from pathlib import Path

import pytest

from autochannel import cli
from autochannel.config import get_settings


def test_repair_subcommand_returns_zero(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["repair"]) == 0
    assert "reparo: nada a fazer (T11)" in capsys.readouterr().out


def test_repair_flag_returns_zero(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--repair"]) == 0
    assert "reparo: nada a fazer (T11)" in capsys.readouterr().out


def test_no_command_shows_help_and_fails(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main([]) == 2
    assert "usage" in capsys.readouterr().out.lower()


def test_serve_no_listen_creates_folders_and_schema(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    data = tmp_path / "instalacao" / "data"
    monkeypatch.chdir(tmp_path)  # sem .env do repositório
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("STORAGE_ROOT", raising=False)
    monkeypatch.setenv("AUTOCHANNEL_DATA_DIR", str(data))
    get_settings.cache_clear()
    try:
        assert cli.main(["serve", "--no-listen"]) == 0
    finally:
        get_settings.cache_clear()

    assert (data / "storage").is_dir()
    assert (tmp_path / "instalacao" / "backups").is_dir()
    with sqlite3.connect(data / "autochannel.db") as conn:
        tables = {row[0] for row in conn.execute("select name from sqlite_master")}
    assert "alembic_version" in tables
