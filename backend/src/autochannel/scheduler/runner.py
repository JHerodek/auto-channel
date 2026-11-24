"""Agendador (APScheduler 3.x) no mesmo processo da API: ceifador e expurgo de eventos."""

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.db.base import utcnow
from autochannel.jobs.events import purge_old_events
from autochannel.jobs.queue import enqueue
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


async def run_storage_cleanup(session_factory: async_sessionmaker[AsyncSession]) -> None:
    """Agenda a limpeza diária de disco (F1-T28): a execução fica com o worker, na fila."""
    async with session_factory() as session:
        await enqueue(session, "storage.cleanup", {}, now=utcnow(), idempotency_key=None)
        await session.commit()


async def run_analytics_schedule(session_factory: async_sessionmaker[AsyncSession]) -> None:
    """Agenda a coleta diária do analytics (F4-T01): o job decide o que já venceu."""
    async with session_factory() as session:
        await enqueue(session, "analytics.schedule", {}, now=utcnow(), idempotency_key=None)
        await session.commit()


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
    scheduler.add_job(
        run_storage_cleanup,
        "cron",
        hour=4,
        args=[session_factory],
        id="storage_cleanup",
        replace_existing=True,
    )
    scheduler.add_job(
        run_analytics_schedule,
        "cron",
        hour=5,
        args=[session_factory],
        id="analytics_schedule",
        replace_existing=True,
    )
    return scheduler
