"""Operações da fila no SQLite: enfileirar, reservar (atômico), concluir e estender lease.

Todas recebem a sessão de quem chama e não fazem commit: a transação é de quem chamou
(a máquina de estados enfileira na mesma transação que muda o estado, ARQUITETURA §4.3).
"""

import random
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import String, cast, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.job import Job
from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import DeferredError, PermanentError, sanitize_error_message
from autochannel.jobs.events import record_event
from autochannel.jobs.policies import get_policy
from autochannel.jobs.ratelimit import Limits, RateLimiter, get_limits
from autochannel.jobs.retry import compute_delay
from autochannel.jobs.types import Capability, JobStatus

log = structlog.get_logger()

# Transbordo (limite local estourado): recebe a sessão e devolve o nome da reserva autorizada.
OverflowHook = Callable[..., Awaitable[str | None]]
OVERFLOW_REASONS = ("rpm", "rpd")  # só o limite local; 429 real (penalty) segue esperando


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
    """Cria o job. Com `idempotency_key` repetida, devolve o job que já existe.

    A chave é global, então precisa incluir o projeto: reusar a chave em outro projeto é erro,
    em vez de devolver em silêncio o job de outro canal. Job terminal sem sucesso (failed, dead,
    cancelled) libera a chave, para a mesma produção poder ser refeita.
    """
    if idempotency_key is not None:
        existing = await _by_idempotency_key(session, idempotency_key)
        if existing is not None:
            reused = await _reuse_or_release(session, existing, project_id)
            if reused is not None:
                return reused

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
        reused = await _reuse_or_release(session, existing, project_id)
        if reused is None:
            raise
        return reused
    return job


_RETRYABLE_TERMINAL = {
    JobStatus.FAILED.value,
    JobStatus.DEAD.value,
    JobStatus.CANCELLED.value,
}


async def _reuse_or_release(
    session: AsyncSession, existing: Job, project_id: uuid.UUID | None
) -> Job | None:
    """Devolve o job existente, ou None se a chave foi liberada (terminal sem sucesso)."""
    if existing.project_id != project_id:
        raise DomainError(
            code="jobs.idempotency_conflict",
            title="A chave de idempotência já pertence a outro projeto",
            status=409,
        )
    if existing.status in _RETRYABLE_TERMINAL:
        existing.idempotency_key = None
        await session.flush()
        return None
    return existing


CANDIDATES_PER_RESERVE = 20
MAX_RESERVE_ROUNDS = 5


async def _leased_count(session: AsyncSession, rate_key: str) -> int:
    result = await session.execute(
        select(func.count())
        .select_from(Job)
        .where(Job.status == JobStatus.LEASED.value, Job.rate_key == rate_key)
    )
    return int(result.scalar_one())


async def _claim(
    session: AsyncSession, job_id: uuid.UUID, worker_id: str, *, now: datetime, lease_seconds: int
) -> Job | None:
    statement = (
        update(Job)
        .where(Job.id == job_id, Job.status == JobStatus.QUEUED.value)
        .values(
            status=JobStatus.LEASED.value,
            lease_owner=worker_id,
            worker_id=worker_id,
            lease_expires_at=now + timedelta(seconds=lease_seconds),
            attempts=Job.attempts + 1,
            started_at=func.coalesce(Job.started_at, now),
        )
        .returning(Job)
        .execution_options(synchronize_session=False)
    )
    return (await session.execute(statement)).scalars().first()


async def _defer(
    session: AsyncSession, job_id: uuid.UUID, *, now: datetime, wait_seconds: float
) -> None:
    """Adia o job sem gastar tentativa: continua `queued`, com `run_after` no futuro."""
    await session.execute(
        update(Job)
        .where(Job.id == job_id, Job.status == JobStatus.QUEUED.value)
        .values(run_after=now + timedelta(seconds=wait_seconds))
        .execution_options(synchronize_session=False)
    )


async def reserve(
    session: AsyncSession,
    worker_id: str,
    capabilities: set[Capability],
    *,
    now: datetime,
    lease_seconds: int = 60,
    limits_for: Callable[[str], Limits] = get_limits,
    limiter: RateLimiter | None = None,
    overflow: OverflowHook | None = None,
    overflowed: dict[uuid.UUID, str] | None = None,
    job_types: frozenset[str] | None = None,
    exclude_types: frozenset[str] = frozenset(),
    backend: str | None = None,
    only_excluded_by: str | None = None,
) -> Job | None:
    """Reserva o próximo job elegível, respeitando o rate limit do `rate_key`.

    `job_types` (quando dado) restringe a esses tipos; `exclude_types` nunca entra na reserva
    (F6: o agente só pega `render.segment`, e o worker inline deixa esse tipo para ele).

    Olha até CANDIDATES_PER_RESERVE candidatos na ordem da fila. Sem `rate_key`, reserva direto.
    Com `rate_key`: respeita `concurrency` (conta leases ativos) e o token bucket; quando nega,
    adia o job (`run_after`) sem gastar tentativa. A reserva é um UPDATE condicional
    (`status = 'queued'`), e `BEGIN IMMEDIATE` (db/engine.py) serializa as escritas.

    `overflow`: quando o limite local (rpm/rpd) nega, o hook pode autorizar uma reserva (já
    sujeita ao limitador dela); o job é reservado mesmo assim e `overflowed[job.id]` recebe o
    nome da reserva. Sem hook, ou sem reserva disponível, o job é adiado como sempre.

    `backend` (F6-T03b): pula jobs cujo `payload.excluded_backends` contém esse backend (o Lambda
    não pega o que já recusou). `only_excluded_by`: só pega jobs que excluem esse backend (o
    inline pega o que o Lambda devolveu). Os dois filtram no SQL pelo texto do JSON e confirmam
    no Python, porque o SQL sozinho casaria outras chaves com o mesmo texto.
    """
    if not capabilities:
        return None
    limiter = limiter or RateLimiter()
    # Chaves com concorrência saturada saem da consulta nas rodadas seguintes: sem isso, 20+ jobs
    # de um provedor saturado ocupariam todos os candidatos e travariam os jobs de outras chaves.
    saturated: set[str] = set()
    for _round in range(MAX_RESERVE_ROUNDS):
        statement = (
            select(Job.id, Job.rate_key, Job.project_id)
            .where(
                Job.status == JobStatus.QUEUED.value,
                Job.run_after <= now,
                Job.required_capability.in_([c.value for c in capabilities]),
            )
            .order_by(Job.priority, Job.created_at)
            .limit(CANDIDATES_PER_RESERVE)
        )
        if job_types is not None:
            statement = statement.where(Job.type.in_(sorted(job_types)))
        if exclude_types:
            statement = statement.where(Job.type.not_in(sorted(exclude_types)))
        if saturated:
            statement = statement.where(or_(Job.rate_key.is_(None), Job.rate_key.not_in(saturated)))
        if backend is not None:
            statement = statement.where(_payload_has(backend) == 0)
        if only_excluded_by is not None:
            statement = statement.where(_payload_has(only_excluded_by) > 0)
        candidates = (await session.execute(statement)).all()
        learned = False
        for job_id, rate_key, project_id in candidates:
            if not await _eligible_for_backend(session, job_id, backend, only_excluded_by):
                continue
            overflow_info: tuple[str, str] | None = None
            if rate_key is not None:
                limits = limits_for(rate_key)
                if limits.concurrency is not None and (
                    await _leased_count(session, rate_key) >= limits.concurrency
                ):
                    saturated.add(rate_key)
                    learned = True
                    continue
                decision = await limiter.acquire(session, rate_key, limits, now=now)
                if not decision.allowed:
                    reserve_name = None
                    if overflow is not None and decision.reason in OVERFLOW_REASONS:
                        reserve_name = await overflow(
                            session,
                            project_id=project_id,
                            rate_key=rate_key,
                            limiter=limiter,
                            now=now,
                        )
                    if reserve_name is None:
                        await _defer(session, job_id, now=now, wait_seconds=decision.wait_seconds)
                        learned = True
                        continue
                    overflow_info = (reserve_name, decision.reason or "")
            job = await _claim(session, job_id, worker_id, now=now, lease_seconds=lease_seconds)
            if job is not None:
                await record_event(
                    session,
                    job.id,
                    "info",
                    "reserved",
                    {"worker": worker_id, "attempt": job.attempts},
                    now=now,
                )
                if overflow_info is not None:
                    reserve_used, why = overflow_info
                    if overflowed is not None:
                        overflowed[job.id] = reserve_used
                    await record_event(
                        session,
                        job.id,
                        "warning",
                        "reserve_on_local_limit",
                        {"reserve": reserve_used, "reason": why},
                        now=now,
                    )
                    log.warning(
                        "llm_reserve_on_local_limit",
                        job_id=str(job.id),
                        provider=reserve_used,
                        reason=why,
                        rate_key=rate_key,
                    )
                return job
        # Nova rodada só se este lote estava cheio (pode haver mais) e algo foi descartado.
        if len(candidates) < CANDIDATES_PER_RESERVE or not learned:
            return None
    return None


def _payload_has(backend: str) -> Any:
    """Texto do JSON do payload contém `"<backend>"`: filtro de SQL barato (conferido no Python)."""
    return func.instr(cast(Job.payload, String), f'"{backend}"')


async def _eligible_for_backend(
    session: AsyncSession, job_id: uuid.UUID, backend: str | None, only_excluded_by: str | None
) -> bool:
    if backend is None and only_excluded_by is None:
        return True
    payload = await session.scalar(select(Job.payload).where(Job.id == job_id)) or {}
    excluded = (payload or {}).get("excluded_backends") or []
    if backend is not None and backend in excluded:
        return False
    return only_excluded_by is None or only_excluded_by in excluded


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
    job.error = {"code": code, "message": sanitize_error_message(str(exc))}

    if isinstance(exc, DeferredError):
        # Não é falha: a tentativa reservada para esta execução é devolvida.
        job.status = JobStatus.QUEUED.value
        job.run_after = exc.run_after
        job.attempts = max(job.attempts - 1, 0)
        job.error = None
        await record_event(
            session,
            job.id,
            "info",
            "deferred",
            {"code": code, "run_after": exc.run_after.isoformat()},
            now=now,
        )
    elif isinstance(exc, PermanentError):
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
