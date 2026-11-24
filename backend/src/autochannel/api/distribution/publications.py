"""Tela Publicações (F5-T11): listagem, contas com cota e ações de cancelar e tentar de novo.

Listagem por cursor (`Page`), filtros por plataforma e status. As contas mostram a cota usada
pela janela da regra (F5-T10). Cancelar vale para `queued` e `scheduled_remote`; tentar de novo
só para `failed`.
"""

import uuid
from datetime import datetime, timedelta
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.pagination import (
    PageParams,
    decode_time_id_cursor,
    encode_cursor,
    get_page_params,
)
from autochannel.audit.service import audit_request
from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.publication import Publication
from autochannel.db.models.social_account import SocialAccount
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import enqueue
from autochannel.publishers import quota

router = APIRouter(tags=["publications"])

CANCELLABLE = ("queued", "scheduled_remote")
RETRYABLE = ("failed",)


def _platform_quota(rule: quota.QuotaRule, uses: list[datetime], now: datetime) -> dict[str, Any]:
    """Cota usada e próximo reinício, pela janela da regra (F5-T10)."""
    if rule.window == quota.ROLLING_24H:
        used = sum(1 for moment in uses if moment > now - timedelta(hours=24))
    else:
        zone = ZoneInfo(rule.reset_tz)
        today = now.astimezone(zone).date()
        used = sum(1 for moment in uses if moment.astimezone(zone).date() == today)
    decision = quota.check_instants(rule, uses, "publish", now)
    return {
        "used": used,
        "limit": rule.daily_limit,
        "resets_at": decision.next_available_at.isoformat() if decision.next_available_at else None,
    }


@router.get("/projects/{project_id}/publications")
async def list_publications(
    session: SessionDep,
    context: ProjectContextDep,
    params: Annotated[PageParams, Depends(get_page_params)],
    platform: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    query = (
        select(Publication, Production.working_title)
        .join(Production, Production.id == Publication.production_id)
        .where(Publication.project_id == context.project_id)
        .order_by(Publication.created_at.desc(), Publication.id.desc())
    )
    if platform:
        query = query.where(Publication.platform == platform)
    if status:
        query = query.where(Publication.status == status)
    if params.cursor:
        created, cursor_id = decode_time_id_cursor(params.cursor)
        query = query.where(
            (Publication.created_at < created)
            | ((Publication.created_at == created) & (Publication.id < cursor_id))
        )
    rows = (await session.execute(query.limit(params.limit + 1))).all()
    has_more = len(rows) > params.limit
    rows = rows[: params.limit]
    items = [
        {
            "id": str(row.id),
            "production_title": title,
            "platform": row.platform,
            "format": row.format,
            "status": row.status,
            "scheduled_at": row.scheduled_at.isoformat() if row.scheduled_at else None,
            "url": row.url or None,
            "last_error": row.last_error or None,
            "quota_units_used": row.quota_units_used,
        }
        for row, title in rows
    ]
    next_cursor = None
    if has_more and rows:
        last = rows[-1][0]
        next_cursor = encode_cursor([last.created_at.isoformat(), str(last.id)])
    return {"items": items, "next_cursor": next_cursor}


@router.get("/projects/{project_id}/platforms")
async def list_platforms(session: SessionDep, context: ProjectContextDep) -> list[dict[str, Any]]:
    accounts = await session.scalars(
        select(SocialAccount)
        .where(SocialAccount.project_id == context.project_id)
        .order_by(SocialAccount.connected_at)
    )
    now = utcnow()
    result: list[dict[str, Any]] = []
    for account in accounts.all():
        rule = quota.ACCOUNT_RULES.get(account.platform)
        cota: dict[str, Any] | None = None
        if rule is not None:
            uses = await quota.account_uses(session, account.id, uuid.uuid4())
            cota = _platform_quota(rule, uses, now)
        result.append(
            {
                "id": str(account.id),
                "platform": account.platform,
                "label": account.display_name or account.handle,
                "status": account.status,
                "capabilities": dict(account.capabilities or {}),
                "quota": cota,
            }
        )
    return result


async def _publication_or_404(
    session: AsyncSession, context_project: uuid.UUID, publication_id: uuid.UUID
) -> Publication:
    row = await session.get(Publication, publication_id)
    if row is None or row.project_id != context_project:
        raise DomainError(
            code="publication.not_found", title="Publicação não encontrada", status=404
        )
    return row


async def _cancel_queued_job(session: AsyncSession, publication_id: uuid.UUID) -> None:
    await session.execute(
        update(Job)
        .where(Job.idempotency_key == f"publish-upload:{publication_id}", Job.status == "queued")
        .values(status="cancelled")
    )


@router.post("/projects/{project_id}/publications/{publication_id}/actions/cancel")
async def cancel_publication(
    publication_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    context: ProjectContextDep,
) -> dict[str, Any]:
    row = await _publication_or_404(session, context.project_id, publication_id)
    if row.status not in CANCELLABLE:
        raise DomainError(
            code="publication.cannot_cancel",
            title="Esta publicação não pode ser cancelada",
            status=409,
            detail=f"status atual: {row.status}",
        )
    await _cancel_queued_job(session, publication_id)
    row.status = "cancelled"
    row.last_error = "cancelada pelo usuário"
    row.updated_at = utcnow()
    await audit_request(
        session,
        request,
        action="publication.cancel",
        entity="publication",
        entity_id=str(publication_id),
        project_id=context.project_id,
    )
    await session.commit()
    return {"id": str(publication_id), "status": row.status}


@router.post("/projects/{project_id}/publications/{publication_id}/actions/retry", status_code=202)
async def retry_publication(
    publication_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    context: ProjectContextDep,
) -> dict[str, Any]:
    row = await _publication_or_404(session, context.project_id, publication_id)
    if row.status not in RETRYABLE:
        raise DomainError(
            code="publication.cannot_retry",
            title="Só é possível tentar de novo uma publicação que falhou",
            status=409,
            detail=f"status atual: {row.status}",
        )
    now = utcnow()
    row.status = "queued"
    row.last_error = ""
    row.upload_state = None
    row.updated_at = now
    await enqueue(
        session,
        "publish.upload",
        {"publication_id": str(publication_id)},
        now=now,
        project_id=context.project_id,
        idempotency_key=f"publish-upload:{publication_id}:retry:{int(now.timestamp())}",
    )
    await audit_request(
        session,
        request,
        action="publication.retry",
        entity="publication",
        entity_id=str(publication_id),
        project_id=context.project_id,
    )
    await session.commit()
    return {"id": str(publication_id), "status": "queued"}
