"""Estado da Produção na distribuição em várias redes (F5-T19).

Regra: ao agendar pela matriz, a Produção entra em `PUBLISHING` (evento `start_distribution`).
Ela só vira `PUBLISHED` quando **toda** publicação da matriz chegou a um estado final e ao menos
uma foi enviada. Assim o TikTok terminar antes do YouTube não fecha a produção com o vídeo
longo ainda na fila. Sem nenhum envio bem-sucedido a produção fica em `PUBLISHING`, e o
"tentar de novo" da publicação reabre o ciclo.

O "tentar de novo" de uma publicação depois do fechamento reabre a produção
(`reopen_if_closed`); o fim do envio a fecha de novo.

Todas as transições passam pela `ProductionStateMachine` (via `apply_event`), na sessão de quem
chama, que faz o commit.
"""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.production import Production
from autochannel.db.models.publication import Publication
from autochannel.domain.errors import DomainError
from autochannel.pipeline import productions as production_service

# Publicação que chegou à rede, mesmo privada ou agendada lá.
SENT_STATUSES = frozenset({"uploaded", "scheduled_remote", "private_unaudited", "published"})
# `failed` também é o estado de uma publicação cancelada (o modelo não tem `cancelled`).
FINAL_STATUSES = SENT_STATUSES | {"failed", "cancelled"}
DISTRIBUTION_ENTRY = frozenset({"REVIEW", "SCHEDULED"})


async def start_distribution(
    session: AsyncSession, *, project_id: uuid.UUID, production: Production, now: datetime
) -> Production | None:
    """REVIEW/SCHEDULED → PUBLISHING ao agendar pela matriz. Já em andamento: nada a fazer."""
    if production.status not in DISTRIBUTION_ENTRY:
        return None
    return await production_service.apply_event(
        session,
        project_id=project_id,
        production_id=production.id,
        event="start_distribution",
        now=now,
        actor_type="user",
    )


async def reopen_if_closed(
    session: AsyncSession, *, project_id: uuid.UUID, production_id: uuid.UUID, now: datetime
) -> Production | None:
    """PUBLISHED → PUBLISHING quando uma publicação volta à fila (o "tentar de novo")."""
    production = await session.get(Production, production_id)
    if production is None or production.project_id != project_id:
        return None
    if production.status != "PUBLISHED":
        return None
    return await production_service.apply_event(
        session,
        project_id=project_id,
        production_id=production_id,
        event="reopen_distribution",
        now=now,
        actor_type="user",
    )


async def close_if_done(
    session: AsyncSession, *, project_id: uuid.UUID, production_id: uuid.UUID, now: datetime
) -> Production | None:
    """PUBLISHING → PUBLISHED quando toda a matriz terminou e algo foi enviado.

    Devolve a produção atualizada (para o aviso em tempo real) ou `None` se nada mudou.
    """
    statuses = list(
        await session.scalars(
            select(Publication.status).where(
                Publication.project_id == project_id,
                Publication.production_id == production_id,
            )
        )
    )
    if not statuses or any(status not in FINAL_STATUSES for status in statuses):
        return None
    if not any(status in SENT_STATUSES for status in statuses):
        return None
    production = await session.get(Production, production_id)
    if production is None or production.project_id != project_id:
        return None
    if production.status != "PUBLISHING":
        return None  # já publicada, arquivada ou ainda sem iniciar: não é transição válida
    try:
        return await production_service.apply_event(
            session,
            project_id=project_id,
            production_id=production_id,
            event="published",
            now=now,
            actor_type="system",
        )
    except DomainError:
        return None
