"""Cópia do banco (F2-T08, passo 1): consistente mesmo com escrita concorrente em WAL."""

import sqlite3
import threading
from contextlib import closing
from pathlib import Path

from autochannel.backup.sqlite_copy import backup_sqlite


def _make_db(path: Path, rows: int) -> None:
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, label TEXT)")
        conn.executemany(
            "INSERT INTO items (label) VALUES (?)", [(f"linha-{i}",) for i in range(rows)]
        )
        conn.commit()


async def test_backup_passa_no_integrity_check_com_escrita_concorrente(tmp_path: Path) -> None:
    src = tmp_path / "autochannel.db"
    dst = tmp_path / "copia.db"
    _make_db(src, rows=1000)

    stop = threading.Event()

    def writer() -> None:
        conn = sqlite3.connect(src, timeout=10)
        try:
            i = 0
            while not stop.is_set():
                conn.execute("INSERT INTO items (label) VALUES (?)", (f"nova-{i}",))
                conn.commit()
                i += 1
        finally:
            conn.close()

    thread = threading.Thread(target=writer)
    thread.start()
    try:
        await backup_sqlite(src, dst)
    finally:
        stop.set()
        thread.join()

    with closing(sqlite3.connect(dst)) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        count = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    assert count >= 1000
