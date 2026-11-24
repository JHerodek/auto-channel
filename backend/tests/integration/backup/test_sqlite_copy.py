"""Cópia do banco (F2-T08, passo 1): consistente mesmo com escrita concorrente em WAL."""

import sqlite3
import threading
from contextlib import closing
from pathlib import Path

import pytest

from autochannel.backup.sqlite_copy import backup_sqlite, backup_sqlite_sync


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


def test_origem_inexistente_falha_sem_criar_banco_vazio(tmp_path: Path) -> None:
    # Regressão: `sqlite3.connect` criava um banco vazio e o backup "passava" sem dados.
    src = tmp_path / "nao-existe.db"

    with pytest.raises(FileNotFoundError, match="banco de dados não encontrado"):
        backup_sqlite_sync(src, tmp_path / "copia.db")

    assert not src.exists()
    assert not (tmp_path / "copia.db").exists()


def test_caminho_com_caracteres_especiais_funciona_em_modo_somente_leitura(tmp_path: Path) -> None:
    folder = tmp_path / "pasta com #espaço e %"
    folder.mkdir()
    src = folder / "autochannel.db"
    _make_db(src, 3)

    backup_sqlite_sync(src, tmp_path / "copia.db")

    with closing(sqlite3.connect(tmp_path / "copia.db")) as conn:
        assert conn.execute("SELECT count(*) FROM items").fetchone() == (3,)
