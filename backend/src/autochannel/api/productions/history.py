"""Aba Histórico (F3-T04): linha do tempo da produção, do mais novo para o mais antigo.

Mistura versões de roteiro, SEO, narração, renders, aprovações e transições de estado (auditoria).
Paginação por cursor `[instante ISO, id]`; o cursor aponta para o último item entregue.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.pagination import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    Page,
    decode_time_id_cursor,
    encode_cursor,
)
from autochannel.api.productions.common import get_production_or_404
from autochannel.db.models.approval import Approval
from autochannel.db.models.audit_log import AuditLog
from autochannel.db.models.job import Job
from autochannel.db.models.job_event import JobEvent
from autochannel.db.models.render import Render
from autochannel.db.models.script import Script
from autochannel.db.models.seo_metadata import SeoMetadata
from autochannel.db.models.voiceover import Voiceover
from autochannel.domain.errors import DomainError

router = APIRouter(
    prefix="/projects/{project_id}/productions/{production_id}", tags=["productions"]
)


MAX_JOB_EVENTS = 200


class JobEventOut(BaseModel):
    at: datetime
    level: str  # info | warning | error
    message: str
    job_type: str


class HistoryItemOut(BaseModel):
    at: datetime
    kind: str  # script | seo | narration | render | approval | transition
    label: str
    ref_id: str
    actor: str  # sistema | usuário | ""


@dataclass(frozen=True)
class _Item:
    at: datetime
    kind: str
    label: str
    ref_id: uuid.UUID
    actor: str

    def out(self) -> HistoryItemOut:
        return HistoryItemOut(
            at=self.at,
            kind=self.kind,
            label=self.label,
            ref_id=str(self.ref_id),
            actor=self.actor,
        )


def _script_actor(model: str) -> str:
    return "usuário" if model == "manual" or model.startswith("restore:") else "sistema"


def _utc(value: datetime) -> datetime:
    """SQLite devolve instantes sem fuso: tratamos como UTC para ordenar com o cursor."""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


async def _collect(session: AsyncSession, production_id: uuid.UUID) -> list[_Item]:
    items: list[_Item] = []
    scripts = (
        (await session.execute(select(Script).where(Script.production_id == production_id)))
        .scalars()
        .all()
    )
    for script in scripts:
        name = "Roteiro longo" if script.kind == "long" else "Short"
        items.append(
            _Item(
                _utc(script.created_at),
                "script",
                f"{name} v{script.version}",
                script.id,
                _script_actor(script.model),
            )
        )
    seos = (
        (
            await session.execute(
                select(SeoMetadata).where(SeoMetadata.production_id == production_id)
            )
        )
        .scalars()
        .all()
    )
    for seo in seos:
        items.append(_Item(_utc(seo.created_at), "seo", f"SEO v{seo.version}", seo.id, "sistema"))
    voiceovers = (
        (await session.execute(select(Voiceover).where(Voiceover.production_id == production_id)))
        .scalars()
        .all()
    )
    for voiceover in voiceovers:
        items.append(
            _Item(
                _utc(voiceover.created_at), "narration", "Narração gerada", voiceover.id, "sistema"
            )
        )
    renders = (
        (await session.execute(select(Render).where(Render.production_id == production_id)))
        .scalars()
        .all()
    )
    for render in renders:
        label = f"Render v{render.version} · {render.status}"
        if render.render_seconds is not None:
            label += f" · {render.render_seconds:.0f} s"
        items.append(_Item(_utc(render.created_at), "render", label, render.id, "sistema"))
    approvals = (
        (await session.execute(select(Approval).where(Approval.production_id == production_id)))
        .scalars()
        .all()
    )
    for approval in approvals:
        items.append(
            _Item(
                _utc(approval.created_at),
                "approval",
                f"Aprovação: {approval.stage} ({approval.decision})",
                approval.id,
                "usuário",
            )
        )
    audits = (
        (
            await session.execute(
                select(AuditLog).where(
                    AuditLog.entity == "production", AuditLog.entity_id == str(production_id)
                )
            )
        )
        .scalars()
        .all()
    )
    for audit in audits:
        before = (audit.before or {}).get("status", "?")
        after = (audit.after or {}).get("status", "?")
        items.append(
            _Item(
                _utc(audit.at),
                "transition",
                f"{before} → {after}",
                audit.id,
                "usuário" if audit.actor_type == "user" else "sistema",
            )
        )
    return items


@router.get("/history", response_model=Page[HistoryItemOut])
async def get_history(
    production_id: uuid.UUID,
    session: SessionDep,
    context: ProjectContextDep,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: str | None = None,
) -> Page[HistoryItemOut]:
    await get_production_or_404(session, context.project_id, production_id)
    items = sorted(
        await _collect(session, production_id),
        key=lambda item: (item.at, str(item.ref_id)),
        reverse=True,
    )
    if cursor is not None:
        after_at, after_id = decode_time_id_cursor(cursor)
        items = [item for item in items if (item.at, str(item.ref_id)) < (after_at, str(after_id))]
    page = items[:limit]
    next_cursor = None
    if len(items) > limit and page:
        last = page[-1]
        next_cursor = encode_cursor([last.at.isoformat(), str(last.ref_id)])
    return Page[HistoryItemOut](items=[item.out() for item in page], next_cursor=next_cursor)


@router.get("/renders/{render_id}/job-events", response_model=list[JobEventOut])
async def get_render_job_events(
    production_id: uuid.UUID,
    render_id: uuid.UUID,
    session: SessionDep,
    context: ProjectContextDep,
) -> list[JobEventOut]:
    """Logs dos jobs de um render (`render.*`), para o painel do Histórico (F3-T04, passo 4)."""
    await get_production_or_404(session, context.project_id, production_id)
    render = await session.get(Render, render_id)
    if render is None or render.production_id != production_id:
        raise DomainError(code="render.not_found", title="Render não encontrado", status=404)
    jobs = (
        (
            await session.execute(
                select(Job).where(
                    Job.project_id == context.project_id,
                    Job.production_id == production_id,
                    Job.type.like("render.%"),
                )
            )
        )
        .scalars()
        .all()
    )
    job_types = {
        job.id: job.type
        for job in jobs
        if str((job.payload or {}).get("render_id")) == str(render_id)
    }
    if not job_types:
        return []
    events = (
        (
            await session.execute(
                select(JobEvent)
                .where(JobEvent.job_id.in_(job_types.keys()))
                .order_by(JobEvent.at, JobEvent.id)
                .limit(MAX_JOB_EVENTS)
            )
        )
        .scalars()
        .all()
    )
    return [
        JobEventOut(
            at=_utc(event.at),
            level=event.level,
            message=event.message,
            job_type=job_types[event.job_id],
        )
        for event in events
    ]
