"""Insights de retenção (F4-T03): listar, aplicar ao prompt e desfazer.

Rotas por projeto (`/projects/{project_id}/insights`). Aplicar cria uma nova versão do override do
template `script_long`; desfazer desativa essa versão. Nenhuma rota chama o LLM.
"""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.audit.service import client_ip
from autochannel.db.base import utcnow
from autochannel.pipeline.insights import apply_insight, find_insight, list_insights, revert_insight

router = APIRouter(prefix="/projects/{project_id}/insights", tags=["analytics"])


class InsightOut(BaseModel):
    id: uuid.UUID
    report_id: uuid.UUID
    finding: str
    evidence: list[str]
    recommendation: str
    prompt_instruction: str
    applied: bool
    created_at: datetime


def _out(item: dict[str, Any]) -> InsightOut:
    return InsightOut(
        id=uuid.UUID(str(item["id"])),
        report_id=uuid.UUID(str(item["report_id"])),
        finding=str(item["finding"]),
        evidence=[str(entry) for entry in item["evidence"]],
        recommendation=str(item["recommendation"]),
        prompt_instruction=str(item["prompt_instruction"]),
        applied=bool(item.get("applied", False)),
        created_at=item["created_at"],
    )


@router.get("", response_model=list[InsightOut])
async def get_insights(session: SessionDep, context: ProjectContextDep) -> list[InsightOut]:
    return [_out(item) for item in await list_insights(session, context.project_id)]


@router.post("/{insight_id}/actions/apply", response_model=InsightOut)
async def apply(
    insight_id: uuid.UUID,
    session: SessionDep,
    context: ProjectContextDep,
    request: Request,
) -> InsightOut:
    report, index = await find_insight(session, context.project_id, insight_id)
    await apply_insight(
        session,
        project_id=context.project_id,
        report_id=report.id,
        insight_index=index,
        now=utcnow(),
        ip=client_ip(request),
    )
    return await _current(session, context.project_id, insight_id)


@router.post("/{insight_id}/actions/revert", response_model=InsightOut)
async def revert(
    insight_id: uuid.UUID,
    session: SessionDep,
    context: ProjectContextDep,
    request: Request,
) -> InsightOut:
    report, index = await find_insight(session, context.project_id, insight_id)
    await revert_insight(
        session,
        project_id=context.project_id,
        report_id=report.id,
        insight_index=index,
        now=utcnow(),
        ip=client_ip(request),
    )
    return await _current(session, context.project_id, insight_id)


async def _current(session: SessionDep, project_id: uuid.UUID, insight_id: uuid.UUID) -> InsightOut:
    report, index = await find_insight(session, project_id, insight_id)
    item = {
        **report.content["insights"][index],
        "report_id": str(report.id),
        "created_at": report.created_at,
    }
    return _out(item)
