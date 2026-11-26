"""Presença dos agentes (F6-T01a, passo 5): `online` enquanto o batimento é recente."""

from datetime import UTC, datetime, timedelta
from typing import Final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.render_agent import RenderAgent

ONLINE_HEARTBEAT_EVERY_S: Final = 15  # intervalo pedido ao agente nos batimentos
ONLINE_WINDOW: Final = timedelta(seconds=45)  # 3 batimentos perdidos = offline


def agent_status(*, status: str, last_seen_at: datetime | None, now: datetime) -> str:
    """`revoked` vence; sem batimento recente o agente está `offline`."""
    if status == "revoked":
        return "revoked"
    if last_seen_at is None:
        return "offline"
    if last_seen_at.tzinfo is None:  # SQLite devolve datetimes sem fuso; o banco guarda UTC
        last_seen_at = last_seen_at.replace(tzinfo=UTC)
    if now - last_seen_at > ONLINE_WINDOW:
        return "offline"
    return "online"


AGENT_SEGMENT_TYPES: Final = frozenset({"render.segment"})


async def excluded_while_agent_online(
    session_factory: async_sessionmaker[AsyncSession],
) -> frozenset[str]:
    """Com agente online, o worker inline não pega `render.segment` (F6-T01a, passo 4)."""
    async with session_factory() as session:
        agents = (await session.execute(select(RenderAgent.status, RenderAgent.last_seen_at))).all()
        await session.commit()
    now = utcnow()
    if any(agent_status(status=st, last_seen_at=seen, now=now) == "online" for st, seen in agents):
        return AGENT_SEGMENT_TYPES
    return frozenset()
