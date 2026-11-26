"""Ações em massa e tabela de transições para o Kanban (F3-T05, passos 1 e 4).

Cada item roda na sua própria transação: um item recusado não desfaz os outros. A resposta diz,
item a item, se o evento foi aceito e, quando não foi, o código do erro.
"""

import uuid

from fastapi import APIRouter
from pydantic import BaseModel, Field

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.productions.actions import ACTIONS
from autochannel.db.base import utcnow
from autochannel.db.models.production import Production
from autochannel.domain.errors import DomainError
from autochannel.domain.production import fixed_transitions
from autochannel.pipeline import productions as service
from autochannel.pipeline.timeline_mix import ensure_edited_render_current

router = APIRouter(prefix="/projects/{project_id}/productions", tags=["productions"])
transitions_router = APIRouter(tags=["productions"])
PUBLIC_EVENTS = frozenset(ACTIONS.values())


class BulkIn(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=100)
    event: str


class BulkItemOut(BaseModel):
    id: uuid.UUID
    ok: bool
    error: str | None = None


class BulkOut(BaseModel):
    results: list[BulkItemOut]


@router.post("/actions/bulk", response_model=BulkOut)
async def run_bulk_action(body: BulkIn, session: SessionDep, context: ProjectContextDep) -> BulkOut:
    if body.event not in PUBLIC_EVENTS:
        raise DomainError(
            code="production.unknown_event",
            title="Evento desconhecido",
            status=422,
            errors=[{"field": "event", "message": "use um evento público da esteira"}],
        )
    results: list[BulkItemOut] = []
    for production_id in body.ids:
        try:
            production = await session.get(Production, production_id)
            if production is None or production.project_id != context.project_id:
                raise DomainError(
                    code="production.not_found", title="Produção não encontrada", status=404
                )
            if body.event in ("schedule", "export"):
                await ensure_edited_render_current(session, production_id)
            await service.apply_event(
                session,
                project_id=context.project_id,
                production_id=production_id,
                event=body.event,
                now=utcnow(),
                actor_id="local",
            )
            await session.commit()
            results.append(BulkItemOut(id=production_id, ok=True))
        except DomainError as error:
            await session.rollback()
            results.append(BulkItemOut(id=production_id, ok=False, error=error.code))
    return BulkOut(results=results)


@transitions_router.get("/production-transitions")
async def list_transitions() -> list[dict[str, object]]:
    """Origem e destino das transições de destino fixo (a mesma tabela que a máquina usa)."""
    return fixed_transitions()
