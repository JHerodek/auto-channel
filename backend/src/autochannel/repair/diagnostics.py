"""Diagnóstico somente leitura da instalação (F2-T12, passo 1).

Reusa as verificações de leitura do `--repair` (F2-T11) e não corrige nada: sem checkpoint, sem
migração, sem limpeza de cache, sem remover PID.
"""

import asyncio
import shutil
from typing import Any

from autochannel.config import DataPaths, data_paths, get_settings
from autochannel.db.migrate import alembic_head
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.render.ffmpeg.binaries import ffmpeg_path, ffprobe_path
from autochannel.repair.caches import check_ffmpeg
from autochannel.repair.database import check_integrity, current_revision
from autochannel.repair.report import Status, StepResult

LOW_DISK_BYTES = 1 * 1024**3
LARGE_WAL_BYTES = 64 * 1024**2


def run_diagnostics(paths: DataPaths) -> list[StepResult]:
    """Leituras da instalação. Nenhuma escreve no disco."""
    results = [check_integrity(paths.db)]
    if paths.db.exists():
        current = current_revision(paths.db)
        if current == alembic_head():
            results.append(StepResult("esquema", Status.OK, "esquema do banco na versão atual"))
        else:
            results.append(
                StepResult(
                    "esquema",
                    Status.WARN,
                    "há migrações pendentes; o reparo aplica a atualização do banco",
                )
            )
    wal = paths.db.with_name(paths.db.name + "-wal")
    wal_bytes = wal.stat().st_size if wal.exists() else 0
    if wal_bytes > LARGE_WAL_BYTES:
        results.append(
            StepResult(
                "WAL",
                Status.WARN,
                f"WAL grande ({wal_bytes // (1024 * 1024)} MB); o reparo consolida",
            )
        )
    else:
        results.append(StepResult("WAL", Status.OK, "WAL de tamanho normal"))
    free = shutil.disk_usage(paths.storage if paths.storage.exists() else paths.db.parent).free
    if free < LOW_DISK_BYTES:
        results.append(
            StepResult("espaço em disco", Status.WARN, "menos de 1 GB livre na pasta de dados")
        )
    else:
        results.append(StepResult("espaço em disco", Status.OK, "espaço suficiente"))
    results.append(check_ffmpeg())
    return results


def ffmpeg_versions() -> dict[str, str]:
    """Caminhos das ferramentas do FFmpeg, para o pacote de diagnóstico (sem saída de comando)."""
    try:
        return {"ffmpeg": ffmpeg_path().name, "ffprobe": ffprobe_path().name}
    except Exception:  # FFmpeg ausente: o diagnóstico registra isso no próprio passo
        return {"ffmpeg": "ausente", "ffprobe": "ausente"}


DIAGNOSTICS_JOB = "system.diagnostics"


@job_handler(DIAGNOSTICS_JOB)
async def run_diagnostics_job(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    paths = data_paths(get_settings())
    steps = await asyncio.to_thread(run_diagnostics, paths)
    return {
        "steps": [{"step": r.step, "status": r.status.value, "message": r.message} for r in steps]
    }
