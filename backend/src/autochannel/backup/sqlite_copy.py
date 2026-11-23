"""Cópia consistente do SQLite pela API de backup online (segura com o app rodando, em WAL)."""

import asyncio
import sqlite3
from contextlib import closing
from pathlib import Path


class BackupIntegrityError(RuntimeError):
    """A cópia do banco não passou no `PRAGMA integrity_check`."""


def readonly_uri(path: Path) -> str:
    """URI SQLite somente leitura (caracteres especiais do caminho vão percent-encoded)."""
    return f"{path.resolve().as_uri()}?mode=ro"


def backup_sqlite_sync(src: Path, dst: Path) -> None:
    # `connect(src)` cria um banco vazio se o caminho não existe: o backup "passaria" sem dados.
    if not src.is_file():
        raise FileNotFoundError(f"banco de dados não encontrado: {src}")
    with (
        closing(sqlite3.connect(readonly_uri(src), uri=True)) as source,
        closing(sqlite3.connect(dst)) as target,
    ):
        source.backup(target)
        row = target.execute("PRAGMA integrity_check").fetchone()
    if row is None or row[0] != "ok":
        dst.unlink(missing_ok=True)
        raise BackupIntegrityError(f"cópia do banco inválida: {row!r}")


async def backup_sqlite(src: Path, dst: Path) -> None:
    """Copia `src` para `dst` sem parar as escritas. Falha com `BackupIntegrityError`."""
    await asyncio.to_thread(backup_sqlite_sync, src, dst)
