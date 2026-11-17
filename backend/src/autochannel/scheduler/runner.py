"""Agendador (APScheduler 3.x) no mesmo processo da API: ceifador e expurgo de eventos."""

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.db.base import utcnow
from autochannel.jobs.events import purge_old_events
from autochannel.jobs.reaper import reap_expired


async def run_reaper(session_factory: async_sessionmaker[AsyncSession]) -> int:
    async with session_factory() as session:
        reaped = await reap_expired(session, now=utcnow())
        await session.commit()
        return reaped


async def run_purge(session_factory: async_sessionmaker[AsyncSession]) -> int:
    async with session_factory() as session:
        removed = await purge_old_events(session, now=utcnow())
        await session.commit()
        return removed


def build_scheduler(session_factory: async_sessionmaker[AsyncSession]) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(
        run_reaper,
        "interval",
        seconds=30,
        args=[session_factory],
        id="reaper",
        coalesce=True,
        max_instances=1,
        replace_existing=True,
    )
    scheduler.add_job(
        run_purge,
        "cron",
        hour=3,
        args=[session_factory],
        id="purge_job_events",
        replace_existing=True,
    )
    return scheduler
