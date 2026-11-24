"""Calendário editorial (F3-T06, passo 1): publicações agendadas por período e reagendamento."""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import select

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.db.base import utcnow
from autochannel.db.models.production import Production
from autochannel.db.models.publication import Publication
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import enqueue

router = APIRouter(prefix="/projects/{project_id}", tags=["calendar"])

RESCHEDULABLE = frozenset({"queued", "scheduled_remote"})
# Janelas sugeridas (horário local do projeto; ARQUITETURA §5.4, namespace `schedule`).
SUGGESTED_WINDOWS: list[dict[str, str]] = [
    {"start": "12:00", "end": "15:00"},
    {"start": "18:00", "end": "21:00"},
]


class CalendarItemOut(BaseModel):
    publication_id: uuid.UUID
    production_id: uuid.UUID
    title: str
    status: str
    scheduled_at: datetime
    platform: str


class CalendarOut(BaseModel):
    items: list[CalendarItemOut]
    suggested_windows: list[dict[str, str]]


class RescheduleIn(BaseModel):
    scheduled_at: datetime


class PublicationOut(BaseModel):
    id: uuid.UUID
    production_id: uuid.UUID
    status: str
    scheduled_at: datetime | None


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


@router.get("/calendar", response_model=CalendarOut)
async def get_calendar(
    session: SessionDep,
    context: ProjectContextDep,
    start: Annotated[date, Query(alias="from")],
    end: Annotated[date, Query(alias="to")],
) -> CalendarOut:
    if end < start:
        raise DomainError(code="calendar.invalid_range", title="Período inválido", status=422)
    lower = datetime.combine(start, time.min, tzinfo=UTC)
    upper = datetime.combine(end + timedelta(days=1), time.min, tzinfo=UTC)
    rows = (
        await session.execute(
            select(Publication, Production)
            .join(Production, Production.id == Publication.production_id)
            .where(
                Publication.project_id == context.project_id,
                Publication.scheduled_at.is_not(None),
                Publication.scheduled_at >= lower,
                Publication.scheduled_at < upper,
            )
            .order_by(Publication.scheduled_at)
        )
    ).all()
    items = [
        CalendarItemOut(
            publication_id=publication.id,
            production_id=production.id,
            title=production.working_title,
            status=publication.status,
            scheduled_at=_utc(publication.scheduled_at),
            platform=publication.platform,
        )
        for publication, production in rows
        if publication.scheduled_at is not None
    ]
    return CalendarOut(items=items, suggested_windows=SUGGESTED_WINDOWS)


@router.patch("/publications/{publication_id}", response_model=PublicationOut)
async def reschedule_publication(
    publication_id: uuid.UUID,
    body: RescheduleIn,
    session: SessionDep,
    context: ProjectContextDep,
) -> PublicationOut:
    publication = await session.get(Publication, publication_id)
    if publication is None or publication.project_id != context.project_id:
        raise DomainError(
            code="publication.not_found", title="Publicação não encontrada", status=404
        )
    if publication.status not in RESCHEDULABLE:
        raise DomainError(
            code="publication.not_reschedulable",
            title="Esta publicação não pode mais ser reagendada",
            status=409,
            detail=f"Status atual: {publication.status}.",
        )
    new_time = _utc(body.scheduled_at)
    if new_time <= utcnow():
        raise DomainError(
            code="calendar.date_in_past",
            title="A data já passou",
            status=422,
            errors=[{"field": "scheduled_at", "message": "escolha um horário futuro"}],
        )
    publication.scheduled_at = new_time
    publication.updated_at = utcnow()
    payload: dict[str, Any] = {
        "production_id": str(publication.production_id),
        "publish_at": new_time.isoformat(),
    }
    await enqueue(
        session,
        "publish.schedule",
        payload,
        now=utcnow(),
        project_id=context.project_id,
        idempotency_key=f"reschedule:{publication.id}:{new_time.isoformat()}",
    )
    await session.commit()
    return PublicationOut(
        id=publication.id,
        production_id=publication.production_id,
        status=publication.status,
        scheduled_at=new_time,
    )
