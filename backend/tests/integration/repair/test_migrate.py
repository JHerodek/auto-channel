import sqlite3
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

from autochannel.db.migrate import resource_path, upgrade_to_head
from autochannel.repair.database import migrate_database
from autochannel.repair.report import Status


def _alembic_config(database_url: str) -> Config:
    cfg = Config(str(resource_path("alembic.ini")))
    cfg.set_main_option("script_location", str(resource_path("migrations")))
    cfg.attributes["database_url"] = database_url
    return cfg


def _head_and_previous() -> tuple[str, str]:
    """Lê a revisão atual e a anterior a ela das migrações, sem fixar números no teste."""
    script = ScriptDirectory(str(resource_path("migrations")))
    head = script.get_current_head()
    assert head is not None
    previous = script.get_revision(head).down_revision
    assert isinstance(previous, str)
    return head, previous


def test_migrate_moves_old_database_to_head_and_keeps_rows(tmp_path: Path) -> None:
    db = tmp_path / "autochannel.db"
    url = f"sqlite+aiosqlite:///{db.as_posix()}"
    head, previous = _head_and_previous()
    command.upgrade(_alembic_config(url), previous)
    with sqlite3.connect(db) as conn:
        conn.execute("update users set name = 'Canal de teste' where singleton = 1")
    conn.close()

    result = migrate_database(db, upgrade_to_head)

    assert result.status is Status.OK
    with sqlite3.connect(db) as conn:
        version = conn.execute("select version_num from alembic_version").fetchone()[0]
        name = conn.execute("select name from users where singleton = 1").fetchone()[0]
    conn.close()
    assert version == head
    assert name == "Canal de teste"


def test_migration_failure_is_attention_without_retry(tmp_path: Path) -> None:
    calls: list[str] = []

    def failing_upgrade(url: str) -> None:
        calls.append(url)
        raise RuntimeError("falha simulada")

    result = migrate_database(tmp_path / "autochannel.db", failing_upgrade)

    assert result.status is Status.ATTENTION
    assert len(calls) == 1
