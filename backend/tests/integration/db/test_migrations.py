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


def test_published_at_backfill_covers_live_publications_only(db_file: Path) -> None:
    cfg = _alembic_config()
    command.upgrade(cfg, "d41e8a5c7b92")
    rows = [
        ("uploaded", None, "vid-1"),
        ("scheduled_remote", "2026-05-01 10:00:00", "vid-2"),
        ("private_unaudited", None, "vid-3"),
        ("uploaded", None, None),
    ]
    with closing(sqlite3.connect(db_file)) as conn:
        for index, (status, scheduled_at, external_id) in enumerate(rows):
            conn.execute(
                "INSERT INTO publications (id, project_id, production_id, social_account_id,"
                " platform, format, status, scheduled_at, use_native_schedule, external_id, url,"
                " last_error, quota_units_used, comments_disabled, created_at, updated_at)"
                " VALUES (?, 'p', ?, 'a', 'youtube', 'long', ?, ?, 1, ?, '', '', 0, 0,"
                " '2026-04-01 00:00:00', '2026-04-02 00:00:00')",
                (f"id-{index}", f"prod-{index}", status, scheduled_at, external_id),
            )
        conn.commit()

    command.upgrade(cfg, "head")

    with closing(sqlite3.connect(db_file)) as conn:
        found = dict(conn.execute("SELECT id, published_at FROM publications").fetchall())
    assert found["id-0"] == "2026-04-02 00:00:00"
    assert found["id-1"] == "2026-05-01 10:00:00"
    assert found["id-2"] is None  # private_unaudited: sem promoção automática
    assert found["id-3"] is None  # sem external_id não há vídeo
