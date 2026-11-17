"""Registro de auditoria (MODELO-DADOS §2.5). Cada operação grava uma linha na própria transação."""

import re
import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.audit_log import AuditLog

# Casa por segmento do nome da chave (separado por `_`, `-` ou maiúscula): `access_token` e
# `apiKey` são sensíveis; `max_tokens` e `tokens_in` não (plural não é o segredo).
SENSITIVE = re.compile(
    r"(^|_)(secret|password|passwd|token|api_?key|private_?key|authorization|cookie|"
    r"credential|dek|payload)(_|$)",
    re.IGNORECASE,
)
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
REDACTED = "***"

ActorType = Literal["user", "system", "agent"]


def is_sensitive_key(key: str) -> bool:
    normalized = _CAMEL.sub("_", key).replace("-", "_")
    return SENSITIVE.search(normalized) is not None


def redact(value: Any) -> Any:
    """Troca por `***` o valor de qualquer chave sensível, em profundidade."""
    if isinstance(value, dict):
        return {
            key: REDACTED if is_sensitive_key(str(key)) else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


LOCAL_ACTOR_ID = "local"  # instalação de usuário único (ADR-012)


def client_ip(request: Request | None) -> str | None:
    return request.client.host if request is not None and request.client else None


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


async def audit_request(
    session: AsyncSession,
    request: Request | None,
    *,
    action: str,
    entity: str,
    entity_id: str | None,
    project_id: uuid.UUID | None = None,
    before: Any = None,
    after: Any = None,
) -> None:
    """Auditoria de uma ação do usuário local: ator `local` e IP da requisição."""
    await record(
        session,
        actor_type="user",
        actor_id=LOCAL_ACTOR_ID,
        project_id=project_id,
        action=action,
        entity=entity,
        entity_id=entity_id,
        now=utcnow(),
        before=before,
        after=after,
        ip=client_ip(request),
    )
