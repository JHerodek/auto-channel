import os
import sqlite3
from pathlib import Path

import pytest

from autochannel import cli
from autochannel.config import get_settings
from autochannel.db.migrate import upgrade_to_head


@pytest.fixture
def fake_ffmpeg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """FFmpeg de mentira que responde a `-version`: o reparo não precisa do binário real."""
    for name, env in (("ffmpeg", "FFMPEG_PATH"), ("ffprobe", "FFPROBE_PATH")):
        tool = tmp_path / f"bin-{name}"
        tool.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        tool.chmod(0o755)
        monkeypatch.setenv(env, str(tool))


@pytest.mark.skipif(os.name == "nt", reason="o fake do FFmpeg é um script de shell (POSIX)")
def test_repair_subcommand_repairs_the_given_data_dir(
    tmp_path: Path, fake_ffmpeg: None, capsys: pytest.CaptureFixture[str]
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    upgrade_to_head(f"sqlite+aiosqlite:///{(data / 'autochannel.db').as_posix()}")

    assert cli.main(["repair", "--data-dir", str(data)]) == 0

    out = capsys.readouterr().out
    assert "[ok] integridade" in out
    assert (tmp_path / "logs").is_dir()
    assert len(list((tmp_path / "logs").glob("repair-*.log"))) == 1


@pytest.mark.skipif(os.name == "nt", reason="o fake do FFmpeg é um script de shell (POSIX)")
def test_repair_flag_with_data_dir_returns_zero(tmp_path: Path, fake_ffmpeg: None) -> None:
    data = tmp_path / "data"
    data.mkdir()
    upgrade_to_head(f"sqlite+aiosqlite:///{(data / 'autochannel.db').as_posix()}")

    assert cli.main(["--repair", "--data-dir", str(data)]) == 0
    assert len(list((tmp_path / "logs").glob("repair-*.log"))) == 1


def test_repair_refuses_a_folder_without_database(tmp_path: Path) -> None:
    assert cli.main(["repair", "--data-dir", str(tmp_path / "vazio")]) == 2
    assert not (tmp_path / "vazio").exists()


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
