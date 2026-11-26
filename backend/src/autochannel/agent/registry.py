"""Consulta de presença dos agentes no banco (F6-T01a). Usada pelo worker inline e pelo despacho."""

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.agent.presence import ONLINE_WINDOW_S, REVOKED
from autochannel.db.models.render_agent import RenderAgent


async def any_agent_online(session: AsyncSession, now: datetime) -> bool:
    """Há algum agente não revogado visto dentro da janela de presença?"""
    cutoff = now - timedelta(seconds=ONLINE_WINDOW_S)
    count = await session.scalar(
        select(func.count())
        .select_from(RenderAgent)
        .where(RenderAgent.status != REVOKED, RenderAgent.last_seen_at >= cutoff)
    )
    return bool(count)
