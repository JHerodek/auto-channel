"""Uso de disco e limpeza de cache da instalação (F1-T28, passo 4). Não é por projeto."""

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel

from autochannel.api.deps import SessionDep
from autochannel.audit.service import audit_request
from autochannel.db.base import utcnow
from autochannel.storage.cleanup import apply_plan, load_facts
from autochannel.storage.local import LocalStorage
from autochannel.storage.retention import plan_clean_cache
from autochannel.storage.usage import disk_usage

router = APIRouter(prefix="/storage", tags=["storage"])


class ProjectUsageOut(BaseModel):
    project_id: str
    name: str
    bytes: int


class StorageUsageOut(BaseModel):
    total_bytes: int
    quota_bytes: int
    percent: float
    state: str
    by_project: list[ProjectUsageOut]
    by_kind: dict[str, int]


class CleanCacheOut(BaseModel):
    dry_run: bool
    deleted: int
    bytes: int
    reasons: dict[str, int]


@router.get("/usage", response_model=StorageUsageOut)
async def get_usage(session: SessionDep) -> StorageUsageOut:
    report = await disk_usage(session)
    return StorageUsageOut(
        total_bytes=report.total_bytes,
        quota_bytes=report.quota_bytes,
        percent=report.percent,
        state=report.state,
        by_project=[ProjectUsageOut(**item) for item in report.by_project],
        by_kind=report.by_kind,
    )


@router.post("/actions/clean-cache", response_model=CleanCacheOut)
async def clean_cache(
    request: Request,
    session: SessionDep,
    dry_run: bool = Query(default=False),
) -> CleanCacheOut:
    """Apaga o cache regenerável. Com `dry_run=true` só mostra o que sairia e quanto espaço."""
    assets, productions = await load_facts(session)
    storage = LocalStorage(request.app.state.storage_root)
    result = await apply_plan(
        session,
        storage,
        plan_clean_cache(assets, productions, utcnow()),
        dry_run=dry_run,
    )
    if not dry_run:
        after: dict[str, Any] = {"deleted": result.deleted, "bytes": result.bytes_freed}
        await audit_request(
            session,
            request,
            action="storage.clean_cache",
            entity="storage",
            entity_id=None,
            after=after,
        )
    await session.commit()
    return CleanCacheOut(
        dry_run=dry_run,
        deleted=result.deleted,
        bytes=result.bytes_freed,
        reasons=result.reasons,
    )
