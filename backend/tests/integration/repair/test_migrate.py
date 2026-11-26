import sqlite3
from pathlib import Path

from alembic import command
from alembic.config import Config

from autochannel.db.migrate import alembic_head, resource_path, upgrade_to_head
from autochannel.repair.database import migrate_database
from autochannel.repair.report import Status

OLD_REVISION = "0027"  # um passo antes de `head` (cad58d3d74ea)


def _alembic_config(database_url: str) -> Config:
    cfg = Config(str(resource_path("alembic.ini")))
    cfg.set_main_option("script_location", str(resource_path("migrations")))
    cfg.attributes["database_url"] = database_url
    return cfg


def test_migrate_moves_old_database_to_head_and_keeps_rows(tmp_path: Path) -> None:
    db = tmp_path / "autochannel.db"
    url = f"sqlite+aiosqlite:///{db.as_posix()}"
    command.upgrade(_alembic_config(url), OLD_REVISION)
    with sqlite3.connect(db) as conn:
        conn.execute("update users set name = 'Canal de teste' where singleton = 1")
    conn.close()

    result = migrate_database(db, upgrade_to_head)

    assert result.status is Status.OK
    with sqlite3.connect(db) as conn:
        version = conn.execute("select version_num from alembic_version").fetchone()[0]
        name = conn.execute("select name from users where singleton = 1").fetchone()[0]
    conn.close()
    assert version == alembic_head()
    assert name == "Canal de teste"


def test_migration_failure_is_attention_without_retry(tmp_path: Path) -> None:
    calls: list[str] = []

    def failing_upgrade(url: str) -> None:
        calls.append(url)
        raise RuntimeError("falha simulada")

    result = migrate_database(tmp_path / "autochannel.db", failing_upgrade)

    assert result.status is Status.ATTENTION
    assert len(calls) == 1
