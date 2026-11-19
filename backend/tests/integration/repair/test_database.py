import hashlib
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

from autochannel.repair.database import check_integrity
from autochannel.repair.report import Status


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _make_db(path: Path) -> None:
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("create table projects(id integer primary key, name text)")
        conn.executemany(
            "insert into projects(name) values(?)",
            [(f"canal {i} " + "x" * 300,) for i in range(400)],
        )
    conn.close()


def _corrupt_middle(path: Path) -> None:
    data = bytearray(path.read_bytes())
    middle = len(data) // 2
    data[middle : middle + 2048] = b"\xff" * 2048
    path.write_bytes(bytes(data))


def test_missing_database_is_a_new_install(tmp_path: Path) -> None:
    result = check_integrity(tmp_path / "autochannel.db")
    assert result.status is Status.OK
    assert not (tmp_path / "autochannel.db").exists()


def test_healthy_database_is_ok(tmp_path: Path) -> None:
    db = tmp_path / "autochannel.db"
    _make_db(db)
    assert check_integrity(db).status is Status.OK


def test_corrupted_database_is_attention_and_untouched(tmp_path: Path) -> None:
    db = tmp_path / "autochannel.db"
    _make_db(db)
    _corrupt_middle(db)
    # Pré-condição: o arquivo está mesmo corrompido (checado numa cópia, sem tocar o original).
    copy = tmp_path / "copy.db"
    copy.write_bytes(db.read_bytes())
    with sqlite3.connect(copy) as conn:
        try:
            verdict = conn.execute("PRAGMA integrity_check").fetchone()[0]
        except sqlite3.DatabaseError:
            verdict = "error"
    assert verdict != "ok"
    before = _sha256(db)

    result = check_integrity(db)

    assert result.status is Status.ATTENTION
    assert "não** foram alterados" in result.message
    assert _sha256(db) == before


def test_checkpoint_consolidates_leftover_wal(tmp_path: Path) -> None:
    """Simula queda com WAL grande: copia o banco e o -wal enquanto um escritor ainda os usa."""
    from autochannel.repair.database import checkpoint_wal

    live = tmp_path / "live"
    live.mkdir()
    writer = sqlite3.connect(live / "autochannel.db", isolation_level=None)
    writer.execute("PRAGMA journal_mode=WAL")
    writer.execute("PRAGMA wal_autocheckpoint=0")
    writer.execute("create table t(x text)")
    writer.execute("BEGIN")
    writer.executemany("insert into t values(?)", [("y" * 500,)] * 200)
    writer.execute("COMMIT")

    crashed = tmp_path / "crashed"
    crashed.mkdir()
    shutil.copy(live / "autochannel.db", crashed / "autochannel.db")
    shutil.copy(live / "autochannel.db-wal", crashed / "autochannel.db-wal")
    writer.close()

    result = checkpoint_wal(crashed / "autochannel.db")

    assert result.status is Status.FIXED
    assert "WAL consolidado" in result.message
    with closing(sqlite3.connect(crashed / "autochannel.db")) as conn:
        assert conn.execute("select count(*) from t").fetchone() == (200,)


def test_checkpoint_without_pending_frames_is_ok(tmp_path: Path) -> None:
    from autochannel.repair.database import checkpoint_wal

    db = tmp_path / "autochannel.db"
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("create table t(x)")
    conn.close()

    assert checkpoint_wal(db).status is Status.OK
