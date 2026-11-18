"""Rotas de ideias, em `/projects/{project_id}/ideas` (api-conventions).

Geração responde 202 com o job. Aprovar cria a produção em IDEA e aplica o evento da máquina de
estados, que enfileira `script.generate`, tudo na mesma transação.
"""

import hashlib
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.ideas.schemas import GenerateIn, IdeaOut, JobAccepted, ManualIdeaIn
from autochannel.api.pagination import Page, decode_cursor, encode_cursor
from autochannel.audit.service import audit_request
from autochannel.db.base import utcnow
from autochannel.db.models.idea import Idea
from autochannel.db.models.production import Production
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import enqueue
from autochannel.pipeline import productions as production_service
from autochannel.providers.registry import apply_limits, provider_rate_key
from autochannel.settings.service import SettingsService

router = APIRouter(prefix="/projects/{project_id}/ideas", tags=["ideas"])


async def _get_idea(session: SessionDep, project_id: uuid.UUID, idea_id: uuid.UUID) -> Idea:
    row = await session.get(Idea, idea_id)
    if row is None or row.project_id != project_id:
        raise DomainError(code="idea.not_found", title="Ideia não encontrada", status=404)
    return row


@router.post("/actions/generate", status_code=202, response_model=JobAccepted)
async def generate(
    body: GenerateIn, session: SessionDep, context: ProjectContextDep, request: Request
) -> JSONResponse:
    now = utcnow()
    resolved = await SettingsService(session).resolve_for("ai", context.project_id)
    apply_limits(resolved.values)
    # Clique duplo no mesmo minuto gera o mesmo job (chave por projeto, contagem e minuto).
    minute = now.strftime("%Y-%m-%dT%H:%M")
    key = hashlib.sha256(f"{context.project_id}:{body.count}:{minute}".encode()).hexdigest()
    job = await enqueue(
        session,
        "ideation.generate",
        {"project_id": str(context.project_id), "count": body.count},
        now=now,
        project_id=context.project_id,
        rate_key=provider_rate_key(resolved.values),
        idempotency_key=key,
    )
    await session.commit()
    return JSONResponse(status_code=202, content={"job_id": str(job.id)})


@router.get("", response_model=Page[IdeaOut])
async def list_ideas(
    session: SessionDep,
    context: ProjectContextDep,
    status: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: str | None = None,
) -> Page[IdeaOut]:
    statement = select(Idea).where(Idea.project_id == context.project_id)
    if status:
        statement = statement.where(Idea.status == status)
    if cursor:
        updated_text, last_id = decode_cursor(cursor)
        last_updated = datetime.fromisoformat(str(updated_text))
        statement = statement.where(
            (Idea.updated_at < last_updated)
            | ((Idea.updated_at == last_updated) & (Idea.id < uuid.UUID(str(last_id))))
        )
    statement = statement.order_by(Idea.updated_at.desc(), Idea.id.desc()).limit(limit + 1)
    rows = list((await session.execute(statement)).scalars().all())
    has_more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = (
        encode_cursor([rows[-1].updated_at.isoformat(), str(rows[-1].id)])
        if has_more and rows
        else None
    )
    return Page[IdeaOut](
        items=[IdeaOut.model_validate(row) for row in rows], next_cursor=next_cursor
    )


@router.post("", status_code=201, response_model=IdeaOut)
async def create_manual(
    body: ManualIdeaIn, session: SessionDep, context: ProjectContextDep, request: Request
) -> IdeaOut:
    now = utcnow()
    row = Idea(
        project_id=context.project_id,
        title=body.title,
        angle=body.angle,
        rationale=body.rationale,
        keywords=body.keywords,
        source="manual",
        status="new",
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    await session.flush()
    return IdeaOut.model_validate(row)


@router.post("/{idea_id}/actions/approve", response_model=IdeaOut)
async def approve(
    idea_id: uuid.UUID, session: SessionDep, context: ProjectContextDep, request: Request
) -> IdeaOut:
    idea = await _get_idea(session, context.project_id, idea_id)
    if idea.status != "new":
        raise DomainError(
            code="idea.invalid_status",
            title="Ideia não pode ser aprovada",
            status=409,
            detail=f"A ideia está '{idea.status}'.",
        )
    now = utcnow()
    production = Production(
        project_id=context.project_id,
        idea_id=idea.id,
        working_title=idea.title,
        status="IDEA",
        created_at=now,
        updated_at=now,
    )
    session.add(production)
    await session.flush()
    await production_service.apply_event(
        session,
        project_id=context.project_id,
        production_id=production.id,
        event="approve_idea",
        now=now,
        actor_id="local",
    )
    idea.status = "approved"
    idea.updated_at = now
    await audit_request(
        session,
        request,
        action="idea.approve",
        entity="idea",
        entity_id=str(idea.id),
        project_id=context.project_id,
        after={"production_id": str(production.id)},
    )
    await session.commit()
    request.app.state.event_bus.publish(
        "idea.updated",
        {"idea_id": str(idea.id), "status": "approved"},
        project_id=context.project_id,
    )
    return IdeaOut.model_validate(idea)


@router.post("/{idea_id}/actions/reject", response_model=IdeaOut)
async def reject(
    idea_id: uuid.UUID, session: SessionDep, context: ProjectContextDep, request: Request
) -> IdeaOut:
    idea = await _get_idea(session, context.project_id, idea_id)
    if idea.status != "new":
        raise DomainError(
            code="idea.invalid_status",
            title="Ideia não pode ser rejeitada",
            status=409,
            detail=f"A ideia está '{idea.status}'.",
        )
    idea.status = "rejected"
    idea.updated_at = utcnow()
    await session.flush()
    return IdeaOut.model_validate(idea)
