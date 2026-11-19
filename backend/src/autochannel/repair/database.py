"""Diagnóstico e manutenção do banco no `--repair` (F2-T11, passos 2 e 3).

Nunca apaga, recria nem tenta consertar dados: a integridade é lida em modo somente leitura.
"""

import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import datetime
from pathlib import Path

from autochannel.repair.report import Status, StepResult

STEP_INTEGRITY = "integridade"
CORRUPT_MESSAGE = (
    "O banco de dados parece corrompido. Seus dados **não** foram alterados. "
    "Restaure um backup pela tela de Backup, em Configurações."
)


def check_integrity(db_path: Path) -> StepResult:
    """Roda `PRAGMA integrity_check` em modo somente leitura. Banco ausente = instalação nova."""
    if not db_path.exists():
        return StepResult(STEP_INTEGRITY, Status.OK, "instalação nova: ainda não há banco")
    uri = f"{db_path.resolve().as_uri()}?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True)) as conn:
            rows = conn.execute("PRAGMA integrity_check").fetchall()
    except sqlite3.DatabaseError:
        return StepResult(STEP_INTEGRITY, Status.ATTENTION, CORRUPT_MESSAGE)
    if len(rows) == 1 and rows[0][0] == "ok":
        return StepResult(STEP_INTEGRITY, Status.OK, "banco íntegro")
    return StepResult(STEP_INTEGRITY, Status.ATTENTION, CORRUPT_MESSAGE)


STEP_WAL = "checkpoint do WAL"
STEP_MIGRATE = "migrações"
MIGRATE_FAILED_MESSAGE = (
    "A atualização do banco falhou. Não abra o app antes de resolver; veja o log do reparo."
)


def checkpoint_wal(db_path: Path) -> StepResult:
    """Consolida o WAL no arquivo principal (`TRUNCATE`). Só roda com o app parado.

    O tamanho do `-wal` é medido antes de abrir a conexão: abrir o banco já recupera o WAL,
    então os contadores do pragma não dizem se havia quadros pendentes.
    """
    wal_file = db_path.with_name(db_path.name + "-wal")
    wal_bytes = wal_file.stat().st_size if wal_file.exists() else 0
    with closing(sqlite3.connect(db_path)) as conn:
        busy, _log_frames, _checkpointed = conn.execute(
            "PRAGMA wal_checkpoint(TRUNCATE)"
        ).fetchone()
    if busy:
        return StepResult(STEP_WAL, Status.WARN, "o banco está em uso; feche o Auto-Channel")
    if wal_bytes > 0:
        return StepResult(STEP_WAL, Status.FIXED, f"WAL consolidado ({wal_bytes // 1024} KB)")
    return StepResult(STEP_WAL, Status.OK, "WAL já estava consolidado")


def migrate_database(db_path: Path, upgrade: Callable[[str], None]) -> StepResult:
    """Aplica as migrações até `head` (uma tentativa só; falha vira `ATTENTION`)."""
    try:
        upgrade(f"sqlite+aiosqlite:///{db_path.as_posix()}")
    except Exception as exc:  # qualquer falha vira relatório, sem retentativa
        detail = f" (causa: {type(exc).__name__})"
        return StepResult(STEP_MIGRATE, Status.ATTENTION, MIGRATE_FAILED_MESSAGE + detail)
    return StepResult(STEP_MIGRATE, Status.OK, "esquema do banco na versão atual")


def current_revision(db_path: Path) -> str | None:
    """Revisão gravada pelo Alembic no banco; `None` se o banco ainda não tem o controle."""
    with closing(sqlite3.connect(db_path)) as conn:
        try:
            row = conn.execute("select version_num from alembic_version").fetchone()
        except sqlite3.OperationalError:
            return None
    return str(row[0]) if row else None


def backup_database(db_path: Path, backups_dir: Path, now: datetime) -> Path:
    """Cópia consistente do banco (API de backup do SQLite) antes de uma migração."""
    backups_dir.mkdir(parents=True, exist_ok=True)
    target = backups_dir / f"pre-repair-{now:%Y%m%d-%H%M%S}.db"
    with closing(sqlite3.connect(db_path)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
    return target
