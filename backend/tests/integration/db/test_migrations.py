import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

from autochannel.config import get_settings

BACKEND_DIR = Path(__file__).resolve().parents[3]


@pytest.fixture
def db_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    path = tmp_path / "migrations.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{path.as_posix()}")
    get_settings.cache_clear()
    yield path
    get_settings.cache_clear()


def _alembic_config() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    return cfg


def _query_one(db_path: Path, sql: str) -> object:
    with closing(sqlite3.connect(db_path)) as conn:
        return conn.execute(sql).fetchone()[0]


def test_upgrade_creates_single_user_and_wal(db_file: Path) -> None:
    cfg = _alembic_config()

    command.upgrade(cfg, "head")

    assert _query_one(db_file, "SELECT count(*) FROM users") == 1
    assert _query_one(db_file, "PRAGMA journal_mode") == "wal"


def test_upgrade_downgrade_upgrade_round_trip(db_file: Path) -> None:
    cfg = _alembic_config()

    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")

    assert _query_one(db_file, "SELECT count(*) FROM users") == 1
    assert _query_one(db_file, "SELECT count(*) FROM projects") == 0


def test_monetization_links_table_appears_and_is_dropped(db_file: Path) -> None:
    cfg = _alembic_config()

    command.upgrade(cfg, "head")
    assert _query_one(db_file, _TABLE_EXISTS_SQL) == 1
    command.downgrade(cfg, "a3f1c7d2e9b4")
    assert _query_one(db_file, _TABLE_EXISTS_SQL) == 0
    command.upgrade(cfg, "head")
    assert _query_one(db_file, _TABLE_EXISTS_SQL) == 1


_TABLE_EXISTS_SQL = (
    "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='monetization_links'"
)
