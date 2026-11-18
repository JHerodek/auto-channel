"""Histórico de aprovações da produção (F1-T26a). Só leitura: quem grava é a máquina de estados."""

import uuid
from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.productions.common import get_production_or_404
from autochannel.db.models.approval import Approval

router = APIRouter(prefix="/projects/{project_id}/productions/{production_id}", tags=["approvals"])


@router.get("/approvals")
async def list_approvals(
    production_id: uuid.UUID, session: SessionDep, context: ProjectContextDep
) -> list[dict[str, Any]]:
    await get_production_or_404(session, context.project_id, production_id)
    rows = await session.execute(
        select(Approval)
        .where(Approval.production_id == production_id, Approval.project_id == context.project_id)
        .order_by(Approval.created_at)
    )
    return [
        {
            "id": str(row.id),
            "stage": row.stage,
            "decision": row.decision,
            "comment": row.comment,
            "snapshot": row.snapshot,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows.scalars().all()
    ]
