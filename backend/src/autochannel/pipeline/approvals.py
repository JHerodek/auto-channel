"""Registro de aprovações (F1-T26a). Chamado por `apply_event` na mesma transação da transição."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.approval import Approval

# Evento da máquina de estados → etapa aprovada. Outros eventos não geram aprovação.
APPROVAL_STAGES: dict[str, str] = {
    "approve_idea": "idea",
    "approve_script": "script",
    "schedule": "final",
    "export": "final",
}


async def record_approval(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    production_id: uuid.UUID,
    stage: str,
    snapshot: dict[str, Any],
    user_id: uuid.UUID | None = None,
    comment: str = "",
    decision: str = "approved",
) -> Approval:
    now = utcnow()
    approval = Approval(
        project_id=project_id,
        production_id=production_id,
        stage=stage,
        decision=decision,
        user_id=user_id,
        comment=comment,
        snapshot=snapshot,
        created_at=now,
        updated_at=now,
    )
    session.add(approval)
    await session.flush()
    return approval
