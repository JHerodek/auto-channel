"""Orquestrador do `--repair` (F2-T11, passo 6).

Antes de tudo, confere que a pasta é mesmo uma instalação (há `autochannel.db`); sem isso não
escreve nada. Ordem: pastas → locks → temporários → integridade → (se íntegro) checkpoint do WAL →
cópia do banco → migrações → cache → FFmpeg. Para em `ATTENTION`, e para antes de qualquer escrita
se o servidor ainda estiver em execução (`WARN` de locks). Nunca apaga dados de usuário.
"""

from datetime import datetime
from pathlib import Path

from autochannel.config import DataPaths, installation_paths
from autochannel.db.migrate import alembic_head, upgrade_to_head
from autochannel.repair.caches import check_ffmpeg, clear_cache, ensure_folders
from autochannel.repair.database import (
    backup_database,
    check_integrity,
    checkpoint_wal,
    current_revision,
    migrate_database,
)
from autochannel.repair.locks import check_pid_file, clean_orphan_files
from autochannel.repair.report import Status, StepResult, exit_code

DB_NAME = "autochannel.db"
KEEP_LOGS = 20
LOG_PREFIX = "repair-"
STEP_INSTALL = "instalação"
NOT_INSTALL_MESSAGE = (
    "A pasta não tem o banco do Auto-Channel (autochannel.db); nada foi alterado. "
    "Confira o caminho de --data-dir."
)


def paths_for(data_dir: Path) -> DataPaths:
    """Pastas da instalação a partir da pasta de dados."""
    return installation_paths(data_dir)


def run_repair(data_dir: Path, now: datetime) -> int:
    """Executa o reparo e devolve 0 (ok), 1 (avisos) ou 2 (precisa de atenção)."""
    data_dir = data_dir.resolve()
    if not (data_dir / DB_NAME).is_file():
        print(NOT_INSTALL_MESSAGE)
        return 2
    paths = paths_for(data_dir)
    results: list[StepResult] = [ensure_folders(paths)]

    pid = check_pid_file(data_dir)
    results.append(pid)
    if pid.status is Status.WARN:
        return _finish(paths, results, now)
    results.append(clean_orphan_files(data_dir))

    integrity = check_integrity(paths.db)
    results.append(integrity)
    if integrity.status is Status.ATTENTION:
        return _finish(paths, results, now)

    wal = checkpoint_wal(paths.db)
    results.append(wal)
    if wal.status is Status.WARN:
        return _finish(paths, results, now)

    if current_revision(paths.db) != alembic_head():
        try:
            copy = backup_database(paths.db, paths.backups, now)
        except OSError as exc:
            results.append(
                StepResult(
                    STEP_INSTALL,
                    Status.ATTENTION,
                    f"não foi possível copiar o banco antes da migração ({type(exc).__name__}); "
                    "a migração não foi aplicada",
                )
            )
            return _finish(paths, results, now)
        results.append(StepResult(STEP_INSTALL, Status.OK, f"cópia do banco em {copy.name}"))
        migration = migrate_database(paths.db, upgrade_to_head)
        results.append(migration)
        if migration.status is Status.ATTENTION:
            return _finish(paths, results, now)

    results.append(clear_cache(paths.cache, data_dir))
    results.append(check_ffmpeg())
    return _finish(paths, results, now)


def _finish(paths: DataPaths, results: list[StepResult], now: datetime) -> int:
    code = exit_code(results)
    lines = [f"Reparo em {now:%Y-%m-%d %H:%M:%S}"]
    lines += [f"[{r.status.value}] {r.step}: {r.message}" for r in results]
    lines.append(f"Código de saída: {code}")
    paths.logs.mkdir(parents=True, exist_ok=True)
    log_file = paths.logs / f"{LOG_PREFIX}{now:%Y%m%d-%H%M%S}.log"
    log_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    _prune_logs(paths.logs)
    print("\n".join(lines[1:]))
    print(f"Log: {log_file}")
    return code


def _prune_logs(logs_dir: Path) -> None:
    """Mantém só os `KEEP_LOGS` relatórios mais recentes (o nome tem data e hora)."""
    logs = sorted(logs_dir.glob(f"{LOG_PREFIX}*.log"))
    for old in logs[:-KEEP_LOGS]:
        old.unlink()
