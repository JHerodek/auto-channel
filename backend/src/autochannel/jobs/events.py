"""Eventos de job: registro e expurgo (30 dias)."""

import uuid
from datetime import datetime, timedelta
from typing import Any, Literal

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.job_event import JobEvent

Level = Literal["info", "warning", "error"]
RETENTION_DAYS = 30


async def record_event(
    session: AsyncSession,
    job_id: uuid.UUID,
    level: Level,
    message: str,
    data: dict[str, Any] | None = None,
    *,
    now: datetime,
) -> JobEvent:
    event = JobEvent(job_id=job_id, at=now, level=level, message=message, data=data)
    session.add(event)
    await session.flush()
    return event


async def purge_old_events(
    session: AsyncSession, *, now: datetime, days: int = RETENTION_DAYS
) -> int:
    cutoff = now - timedelta(days=days)
    result = await session.execute(delete(JobEvent).where(JobEvent.at < cutoff))
    return int(result.rowcount or 0)  # type: ignore[attr-defined]
