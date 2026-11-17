"""Operações da fila no SQLite: enfileirar, reservar (atômico), concluir e estender lease.

Todas recebem a sessão de quem chama e não fazem commit: a transação é de quem chamou
(a máquina de estados enfileira na mesma transação que muda o estado, ARQUITETURA §4.3).
"""

import random
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.job import Job
from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.events import record_event
from autochannel.jobs.policies import get_policy
from autochannel.jobs.retry import compute_delay
from autochannel.jobs.types import Capability, JobStatus


async def _by_idempotency_key(session: AsyncSession, key: str) -> Job | None:
    result = await session.execute(select(Job).where(Job.idempotency_key == key))
    return result.scalar_one_or_none()


async def enqueue(
    session: AsyncSession,
    type_: str,
    payload: dict[str, Any],
    *,
    now: datetime,
    project_id: uuid.UUID | None = None,
    priority: int = 100,
    run_after: datetime | None = None,
    rate_key: str | None = None,
    required_capability: Capability = Capability.IO,
    idempotency_key: str | None = None,
    max_attempts: int = 3,
) -> Job:
    """Cria o job. Com `idempotency_key` repetida, devolve o job que já existe."""
    if idempotency_key is not None:
        existing = await _by_idempotency_key(session, idempotency_key)
        if existing is not None:
            return existing

    job = Job(
        project_id=project_id,
        type=type_,
        payload=payload,
        status=JobStatus.QUEUED.value,
        priority=priority,
        run_after=run_after or now,
        attempts=0,
        max_attempts=max_attempts,
        rate_key=rate_key,
        required_capability=required_capability.value,
        idempotency_key=idempotency_key,
    )
    try:
        async with session.begin_nested():
            session.add(job)
            await session.flush()
            await record_event(session, job.id, "info", "enqueued", {"type": type_}, now=now)
    except IntegrityError:
        # Outra requisição gravou a mesma chave entre a consulta e o insert.
        if idempotency_key is None:
            raise
        existing = await _by_idempotency_key(session, idempotency_key)
        if existing is None:
            raise
        return existing
    return job


async def reserve(
    session: AsyncSession,
    worker_id: str,
    capabilities: set[Capability],
    *,
    now: datetime,
    lease_seconds: int = 60,
) -> Job | None:
    """Reserva um job `queued` de forma atômica: um único UPDATE ... RETURNING.

    Com `BEGIN IMMEDIATE` (ver db/engine.py), só uma transação de escrita roda por vez,
    então dois workers nunca reservam o mesmo job.
    """
    if not capabilities:
        return None
    candidate = (
        select(Job.id)
        .where(
            Job.status == JobStatus.QUEUED.value,
            Job.run_after <= now,
            Job.required_capability.in_([c.value for c in capabilities]),
        )
        .order_by(Job.priority, Job.created_at)
        .limit(1)
        .scalar_subquery()
    )
    statement = (
        update(Job)
        .where(Job.id == candidate)
        .values(
            status=JobStatus.LEASED.value,
            lease_owner=worker_id,
            lease_expires_at=now + timedelta(seconds=lease_seconds),
            attempts=Job.attempts + 1,
            started_at=func.coalesce(Job.started_at, now),
        )
        .returning(Job)
        .execution_options(synchronize_session=False)
    )
    result = await session.execute(statement)
    job = result.scalars().first()
    if job is not None:
        await record_event(
            session,
            job.id,
            "info",
            "reserved",
            {"worker": worker_id, "attempt": job.attempts},
            now=now,
        )
    return job


async def _owned_lease(session: AsyncSession, job_id: uuid.UUID, worker_id: str) -> Job:
    job = await session.get(Job, job_id)
    if job is None or job.status != JobStatus.LEASED.value or job.lease_owner != worker_id:
        raise DomainError(
            code="jobs.lease_lost",
            title="O job não está mais reservado por este worker",
            status=409,
        )
    return job


async def complete(
    session: AsyncSession,
    job_id: uuid.UUID,
    worker_id: str,
    result: dict[str, Any] | None,
    *,
    now: datetime,
) -> Job:
    job = await _owned_lease(session, job_id, worker_id)
    job.status = JobStatus.SUCCEEDED.value
    job.result = result
    job.progress = 1
    job.finished_at = now
    job.lease_owner = None
    job.lease_expires_at = None
    await session.flush()
    await record_event(session, job.id, "info", "succeeded", None, now=now)
    return job


async def fail_job(
    session: AsyncSession,
    job_id: uuid.UUID,
    worker_id: str,
    exc: Exception,
    *,
    now: datetime,
    rng: random.Random | None = None,
) -> Job:
    """Falha do worker: permanente vai para `failed`; transitória volta com atraso ou morre."""
    job = await _owned_lease(session, job_id, worker_id)
    code = getattr(exc, "code", type(exc).__name__)
    job.lease_owner = None
    job.lease_expires_at = None
    job.error = {"code": code, "message": str(exc)}

    if isinstance(exc, PermanentError):
        job.status = JobStatus.FAILED.value
        job.finished_at = now
        await record_event(session, job.id, "error", "failed", {"code": code}, now=now)
    elif job.attempts < job.max_attempts:  # retryable e exceções desconhecidas
        policy = get_policy(job.type)
        # Jitter de backoff não é segredo: PRNG comum basta.
        delay = compute_delay(job.attempts, policy, rng or random.Random())  # noqa: S311
        job.status = JobStatus.QUEUED.value
        job.run_after = now + timedelta(seconds=delay)
        await record_event(
            session,
            job.id,
            "warning",
            "retry_scheduled",
            {"code": code, "delay_seconds": round(delay, 3)},
            now=now,
        )
    else:
        job.status = JobStatus.DEAD.value
        job.finished_at = now
        await record_event(session, job.id, "error", "dead", {"code": code}, now=now)
    await session.flush()
    return job


async def extend_lease(
    session: AsyncSession,
    job_id: uuid.UUID,
    worker_id: str,
    *,
    now: datetime,
    lease_seconds: int = 60,
) -> Job:
    job = await _owned_lease(session, job_id, worker_id)
    job.lease_expires_at = now + timedelta(seconds=lease_seconds)
    await session.flush()
    return job


async def update_progress(
    session: AsyncSession,
    job_id: uuid.UUID,
    worker_id: str,
    progress: float,
    message: str | None = None,
) -> Job:
    job = await _owned_lease(session, job_id, worker_id)
    job.progress = progress
    job.progress_message = message
    await session.flush()
    return job
