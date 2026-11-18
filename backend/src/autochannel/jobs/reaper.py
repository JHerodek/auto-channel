"""Ceifador: devolve à fila os jobs cujo lease expirou (um worker morreu no meio)."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.job import Job
from autochannel.jobs.events import record_event
from autochannel.jobs.types import JobStatus
from autochannel.pipeline.productions import fail_for_job


async def reap_expired(session: AsyncSession, *, now: datetime) -> int:
    """Lease vencido: volta a `queued` mantendo `attempts`; sem tentativas, vai para `dead`."""
    statement = select(Job).where(
        Job.status == JobStatus.LEASED.value,
        Job.lease_expires_at < now,
    )
    expired = (await session.execute(statement)).scalars().all()
    for job in expired:
        await record_event(session, job.id, "warning", "lease_expired", None, now=now)
        job.lease_owner = None
        job.lease_expires_at = None
        if job.attempts >= job.max_attempts:
            job.status = JobStatus.DEAD.value
            job.error = {"code": "jobs.lease_expired"}
            job.finished_at = now
            await fail_for_job(
                session,
                project_id=job.project_id,
                job_type=job.type,
                payload=job.payload,
                now=now,
            )
        else:
            job.status = JobStatus.QUEUED.value
    await session.flush()
    return len(expired)
