"""Rotas de produções e séries, aninhadas em `/projects/{project_id}` (api-conventions).

Ações que mudam estado passam pela máquina de estados (`pipeline.productions.apply_event`).
Eventos internos (script_ready, render_ready, fail…) não são expostos aqui.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import delete, select

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.pagination import Page, decode_cursor, encode_cursor
from autochannel.api.productions.actions import ACTIONS
from autochannel.api.productions.common import get_production_or_404
from autochannel.api.productions.schemas import (
    ExportOut,
    ProductionOut,
    SeriesCreate,
    SeriesOut,
    SeriesPatch,
)
from autochannel.audit.service import audit_request
from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.series import Series
from autochannel.domain.errors import DomainError
from autochannel.pipeline import productions as service
from autochannel.pipeline.compliance import blocking_error, compliance_report
from autochannel.pipeline.timeline_mix import ensure_edited_render_current

router = APIRouter(prefix="/projects/{project_id}", tags=["productions"])

ActionName = Literal[
    "approve-idea",
    "approve-script",
    "regenerate-script",
    "approve-storyboard",
    "schedule",
    "export",
    "retry",
    "archive",
    "restore",
]
ProductionId = Annotated[uuid.UUID, Path()]
PUBLISHING_EVENTS = frozenset({"schedule", "export"})


@router.get("/productions", response_model=Page[ProductionOut])
async def list_productions(
    session: SessionDep,
    context: ProjectContextDep,
    status: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: str | None = None,
) -> Page[ProductionOut]:
    statement = select(Production).where(Production.project_id == context.project_id)
    if status:
        statement = statement.where(Production.status == status)
    if cursor:
        updated_at_text, last_id = decode_cursor(cursor)
        last_updated = datetime.fromisoformat(str(updated_at_text))
        statement = statement.where(
            (Production.updated_at < last_updated)
            | ((Production.updated_at == last_updated) & (Production.id < uuid.UUID(str(last_id))))
        )
    statement = statement.order_by(Production.updated_at.desc(), Production.id.desc()).limit(
        limit + 1
    )
    rows = list((await session.execute(statement)).scalars().all())
    has_more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = None
    if has_more and rows:
        last = rows[-1]
        next_cursor = encode_cursor([last.updated_at.isoformat(), str(last.id)])
    return Page[ProductionOut](
        items=[ProductionOut.model_validate(row) for row in rows], next_cursor=next_cursor
    )


@router.get("/productions/{production_id}", response_model=ProductionOut)
async def get_production(
    production_id: ProductionId, session: SessionDep, context: ProjectContextDep
) -> ProductionOut:
    row = await get_production_or_404(session, context.project_id, production_id)
    return ProductionOut.model_validate(row)


class ActionIn(BaseModel):
    """Corpo opcional de uma ação. Só `schedule` usa: a data da publicação, em UTC."""

    scheduled_at: datetime | None = None


@router.post("/productions/{production_id}/actions/{action}", response_model=ProductionOut)
async def run_action(
    production_id: ProductionId,
    action: ActionName,
    session: SessionDep,
    context: ProjectContextDep,
    request: Request,
    body: ActionIn | None = None,
) -> ProductionOut:
    if ACTIONS[action] in PUBLISHING_EVENTS:
        # Agendar e exportar exigem conformidade sem bloqueio (F1-T22).
        production = await get_production_or_404(session, context.project_id, production_id)
        project = await session.get(Project, production.project_id)
        if project is not None:
            report = await compliance_report(session, production, project)
            if report.blocking:
                raise blocking_error(report)
        # publica o render mais recente: as edições do editor têm de estar nele (ADR-019)
        await ensure_edited_render_current(session, production_id)
    job_payload = _schedule_payload(action, body)
    row = await service.apply_event(
        session,
        project_id=context.project_id,
        production_id=production_id,
        event=ACTIONS[action],
        now=utcnow(),
        actor_id="local",
        job_payload=job_payload,
    )
    await session.commit()  # o evento só sai depois do commit
    service.publish_updated(request.app.state.event_bus, context.project_id, row)
    return ProductionOut.model_validate(row)


@router.get("/productions/{production_id}/export", response_model=ExportOut)
async def get_export(
    production_id: ProductionId, session: SessionDep, context: ProjectContextDep
) -> ExportOut:
    """Pacote da última exportação concluída. O job guarda o caminho no `result`."""
    await get_production_or_404(session, context.project_id, production_id)
    jobs = (
        await session.execute(
            select(Job)
            .where(
                Job.project_id == context.project_id,
                Job.type == "export.package",
                Job.status == "succeeded",
            )
            .order_by(Job.finished_at.desc())
            .limit(200)
        )
    ).scalars()
    wanted = str(production_id)
    for job in jobs:
        if str(job.payload.get("production_id")) == wanted and job.result:
            return ExportOut(path=str(job.result["path"]), files=list(job.result["files"]))
    raise DomainError(
        code="export.not_found",
        title="Nenhuma exportação concluída",
        status=404,
        detail="Exporte a produção antes de consultar o pacote.",
    )


def _schedule_payload(action: str, body: ActionIn | None) -> dict[str, str] | None:
    """Data do agendamento validada: com fuso e no futuro. Vai para o job `publish.schedule`."""
    if action != "schedule" or body is None or body.scheduled_at is None:
        return None
    when = body.scheduled_at
    if when.tzinfo is None:
        raise DomainError(
            code="schedule.naive_datetime",
            title="Data sem fuso",
            status=422,
            detail="Envie a data com fuso (ISO 8601 com Z ou deslocamento).",
        )
    when_utc = when.astimezone(UTC)
    if when_utc <= utcnow():
        raise DomainError(
            code="schedule.in_past",
            title="A data de publicação já passou",
            status=422,
            detail="Escolha um horário futuro.",
        )
    return {"publish_at": when_utc.isoformat()}


@router.delete("/productions/{production_id}", status_code=204)
async def delete_production(
    production_id: ProductionId, session: SessionDep, context: ProjectContextDep, request: Request
) -> Response:
    row = await get_production_or_404(session, context.project_id, production_id)
    if row.status != "ARCHIVED":
        raise DomainError(
            code="production.not_archived",
            title="Só é possível excluir produções arquivadas",
            status=409,
            detail="Arquive a produção antes de excluir.",
        )
    await audit_request(
        session,
        request,
        action="production.delete",
        entity="production",
        entity_id=str(row.id),
        project_id=context.project_id,
        before={"status": row.status, "working_title": row.working_title},
    )
    await session.execute(delete(Production).where(Production.id == row.id))
    return Response(status_code=204)


@router.get("/series", response_model=list[SeriesOut])
async def list_series(session: SessionDep, context: ProjectContextDep) -> list[SeriesOut]:
    statement = (
        select(Series)
        .where(Series.project_id == context.project_id)
        .order_by(Series.position, Series.name)
    )
    return [_series_out(row) for row in (await session.execute(statement)).scalars()]


def _series_out(row: Series) -> SeriesOut:
    refs = row.playlist_refs or {}
    playlist_id = refs.get("youtube")
    return SeriesOut(
        id=row.id,
        project_id=row.project_id,
        name=row.name,
        description=row.description,
        position=row.position,
        auto_playlist=bool(row.auto_playlist),
        youtube_playlist_id=str(playlist_id) if playlist_id else None,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.post("/series", response_model=SeriesOut, status_code=201)
async def create_series(
    body: SeriesCreate, session: SessionDep, context: ProjectContextDep, request: Request
) -> SeriesOut:
    now = utcnow()
    row = Series(
        project_id=context.project_id,
        name=body.name,
        description=body.description,
        position=body.position,
        auto_playlist=body.auto_playlist,
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    await session.flush()
    await audit_request(
        session,
        request,
        action="series.create",
        entity="series",
        entity_id=str(row.id),
        project_id=context.project_id,
        after={"name": row.name},
    )
    return _series_out(row)


@router.patch("/series/{series_id}", response_model=SeriesOut)
async def update_series(
    series_id: uuid.UUID,
    body: SeriesPatch,
    session: SessionDep,
    context: ProjectContextDep,
    request: Request,
) -> SeriesOut:
    row = await session.get(Series, series_id)
    if row is None or row.project_id != context.project_id:
        raise DomainError(code="series.not_found", title="Série não encontrada", status=404)
    before = {"name": row.name, "auto_playlist": bool(row.auto_playlist)}
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    for field, value in changes.items():
        setattr(row, field, value)
    row.updated_at = utcnow()
    await session.flush()
    await audit_request(
        session,
        request,
        action="series.update",
        entity="series",
        entity_id=str(row.id),
        project_id=context.project_id,
        before=before,
        after={"name": row.name, "auto_playlist": bool(row.auto_playlist)},
    )
    return _series_out(row)


@router.delete("/series/{series_id}", status_code=204)
async def delete_series(
    series_id: uuid.UUID, session: SessionDep, context: ProjectContextDep, request: Request
) -> Response:
    row = await session.get(Series, series_id)
    if row is None or row.project_id != context.project_id:
        raise DomainError(code="series.not_found", title="Série não encontrada", status=404)
    await audit_request(
        session,
        request,
        action="series.delete",
        entity="series",
        entity_id=str(row.id),
        project_id=context.project_id,
        before={"name": row.name},
    )
    await session.execute(delete(Series).where(Series.id == row.id))
    return Response(status_code=204)
