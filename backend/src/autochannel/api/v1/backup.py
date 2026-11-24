"""Backup da instalação (F2-T08, passo 3). Não é por projeto; o destino nunca vem do cliente."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header
from pydantic import BaseModel
from sqlalchemy import select

from autochannel.api.deps import SessionDep
from autochannel.backup import jobs as _backup_jobs  # noqa: F401  (registra o handler)
from autochannel.backup.create import BACKUP_PREFIX, BACKUP_SUFFIX
from autochannel.config import data_paths, get_settings
from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.jobs.queue import enqueue

router = APIRouter(prefix="/system", tags=["system"])

BACKUP_JOB = "backup.create"


class BackupIn(BaseModel):
    scope: Literal["data", "full"] = "data"


class BackupJobOut(BaseModel):
    job_id: str


class BackupItemOut(BaseModel):
    name: str
    size_bytes: int
    created_at: datetime


@router.post("/backup", status_code=202, response_model=BackupJobOut)
async def create_backup(
    body: BackupIn,
    session: SessionDep,
    idempotency_key: Annotated[str | None, Header(max_length=100)] = None,
) -> Any:
    """Enfileira o backup. Um clique duplo (ou retry) devolve o job que já está na fila.

    Com `Idempotency-Key`, a mesma chave devolve sempre o mesmo job. Sem ela, vale o mesmo escopo
    enquanto houver um backup `queued` ou `leased`: o storage não é copiado duas vezes juntas.
    """
    if idempotency_key is None:
        pending = (
            (
                await session.execute(
                    select(Job)
                    .where(Job.type == BACKUP_JOB, Job.status.in_(("queued", "leased")))
                    .order_by(Job.created_at)
                )
            )
            .scalars()
            .all()
        )
        for existing in pending:
            if existing.payload.get("scope", "data") == body.scope:
                return BackupJobOut(job_id=str(existing.id))
    job = await enqueue(
        session,
        BACKUP_JOB,
        {"scope": body.scope},
        now=utcnow(),
        idempotency_key=None if idempotency_key is None else f"backup:{idempotency_key}",
    )
    return BackupJobOut(job_id=str(job.id))


@router.get("/backups", response_model=list[BackupItemOut])
def list_backups() -> list[BackupItemOut]:
    folder: Path = data_paths(get_settings()).backups
    if not folder.is_dir():
        return []
    items = []
    for path in sorted(folder.glob(f"{BACKUP_PREFIX}*{BACKUP_SUFFIX}"), reverse=True):
        stat = path.stat()
        items.append(
            BackupItemOut(
                name=path.name,
                size_bytes=stat.st_size,
                created_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC),
            )
        )
    return items
