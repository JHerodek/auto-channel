import shutil
import sqlite3
from pathlib import Path

from autochannel import cli
from autochannel.db.migrate import upgrade_to_head


def _install_with_leftover_wal(data: Path) -> Path:
    """Banco migrado com quadros pendentes no WAL, como após uma queda (cópia do -wal)."""
    data.mkdir()
    db = data / "autochannel.db"
    upgrade_to_head(f"sqlite+aiosqlite:///{db.as_posix()}")
    writer = sqlite3.connect(db, isolation_level=None)
    writer.execute("PRAGMA journal_mode=WAL")
    writer.execute("PRAGMA wal_autocheckpoint=0")
    writer.execute("create table if not exists teste_checkpoint(x text)")
    writer.execute("BEGIN")
    writer.executemany("insert into teste_checkpoint values(?)", [("y" * 500,)] * 200)
    writer.execute("COMMIT")
    saved = data.parent / "saved"
    saved.mkdir()
    shutil.copy(db, saved / db.name)
    shutil.copy(data / "autochannel.db-wal", saved / "autochannel.db-wal")
    writer.close()
    shutil.copy(saved / db.name, db)
    shutil.copy(saved / "autochannel.db-wal", data / "autochannel.db-wal")
    shutil.rmtree(saved)
    assert (data / "autochannel.db-wal").stat().st_size > 0
    return data


def test_checkpoint_empties_the_wal_and_keeps_rows(tmp_path: Path) -> None:
    data = _install_with_leftover_wal(tmp_path / "data")

    assert cli.main(["checkpoint", "--data-dir", str(data)]) == 0

    wal = data / "autochannel.db-wal"
    # O SQLite remove o -wal ao fechar a última conexão, depois de consolidá-lo.
    assert not wal.exists() or wal.stat().st_size == 0
    with sqlite3.connect(data / "autochannel.db") as conn:
        assert conn.execute("select count(*) from teste_checkpoint").fetchone() == (200,)


def test_checkpoint_without_database_does_nothing(tmp_path: Path) -> None:
    empty = tmp_path / "data"
    empty.mkdir()

    assert cli.main(["checkpoint", "--data-dir", str(empty)]) == 0
    assert list(empty.iterdir()) == []
