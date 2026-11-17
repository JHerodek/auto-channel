"""Registro de auditoria (MODELO-DADOS §2.5). Cada operação grava uma linha na própria transação."""

import re
import uuid
from datetime import datetime
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.audit_log import AuditLog

SENSITIVE = re.compile(r"(secret|token|password|payload|api_?key|dek)", re.IGNORECASE)
REDACTED = "***"

ActorType = Literal["user", "system", "agent"]


def redact(value: Any) -> Any:
    """Troca por `***` o valor de qualquer chave sensível, em profundidade."""
    if isinstance(value, dict):
        return {
            key: REDACTED if SENSITIVE.search(str(key)) else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


async def record(
    session: AsyncSession,
    *,
    actor_type: ActorType,
    actor_id: str | None,
    project_id: uuid.UUID | None,
    action: str,
    entity: str,
    entity_id: str | None,
    now: datetime,
    before: Any = None,
    after: Any = None,
    ip: str | None = None,
) -> None:
    """Acrescenta uma linha de auditoria na transação da sessão (sem commit)."""
    session.add(
        AuditLog(
            actor_type=actor_type,
            actor_id=actor_id,
            project_id=project_id,
            action=action,
            entity=entity,
            entity_id=entity_id,
            before=redact(before),
            after=redact(after),
            ip=ip,
            at=now,
        )
    )
    await session.flush()
