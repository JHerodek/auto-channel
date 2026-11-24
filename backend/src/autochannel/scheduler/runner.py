"""Agendador (APScheduler 3.x) no mesmo processo da API: ceifador e expurgo de eventos."""

from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.project import Project
from autochannel.domain.project import ProjectStatus
from autochannel.jobs.events import purge_old_events
from autochannel.jobs.queue import enqueue
from autochannel.jobs.reaper import reap_expired
from autochannel.pipeline.engagement import FETCH_JOB
from autochannel.pipeline.publish import RATE_KEY

COMMENT_SCAN_HOURS = 2


def comment_window_key(now: datetime) -> str:
    """Janela de 2 h (em UTC) da varredura: a mesma janela gera a mesma chave de idempotência."""
    start = now.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    start -= timedelta(hours=start.hour % COMMENT_SCAN_HOURS)
    return start.isoformat()


async def run_comment_scan(
    session_factory: async_sessionmaker[AsyncSession], now: datetime | None = None
) -> int:
    """Enfileira uma varredura de comentários por projeto ativo, uma por janela de 2 h."""
    moment = now or utcnow()
    window = comment_window_key(moment)
    async with session_factory() as session:
        project_ids = (
            await session.scalars(select(Project.id).where(Project.status == ProjectStatus.ACTIVE))
        ).all()
        for project_id in project_ids:
            await enqueue(
                session,
                FETCH_JOB,
                {"project_id": str(project_id)},
                now=moment,
                project_id=project_id,
                rate_key=RATE_KEY,
                idempotency_key=f"{FETCH_JOB}:{project_id}:{window}",
            )
        await session.commit()
    return len(project_ids)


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


async def run_revenue_schedule(session_factory: async_sessionmaker[AsyncSession]) -> None:
    """Agenda a coleta diária de receita (F4-T10): o job enfileira um coletor por projeto."""
    async with session_factory() as session:
        await enqueue(session, "revenue.schedule", {}, now=utcnow(), idempotency_key=None)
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
        run_comment_scan,
        "interval",
        hours=COMMENT_SCAN_HOURS,
        args=[session_factory],
        id="comment_scan",
        coalesce=True,
        max_instances=1,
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
    scheduler.add_job(
        run_revenue_schedule,
        "cron",
        hour=6,
        args=[session_factory],
        id="revenue_schedule",
        replace_existing=True,
    )
    return scheduler
