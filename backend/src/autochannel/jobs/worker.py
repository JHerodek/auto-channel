"""Worker inline: reserva jobs, executa handlers com heartbeat e parada graciosa.

Cada operação usa uma sessão curta (nunca uma sessão para a vida inteira do worker).
"""

import asyncio
import contextlib
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import structlog
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.api.events import EventBus
from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.queue import complete, extend_lease, fail_job, reserve
from autochannel.jobs.registry import JobContext, get_handler
from autochannel.jobs.types import Capability, JobStatus
from autochannel.pipeline.productions import fail_for_job, publish_updated
from autochannel.providers.overflow import ReserveOverflow
from autochannel.providers.registry import forced_reserve
from autochannel.secrets.kek import KekProvider, kek_from_env

DEFAULT_CAPABILITIES = frozenset({Capability.IO, Capability.FFMPEG})
MAX_BACKOFF_SECONDS = 5.0
LEASE_LOST = "jobs.lease_lost"
log = structlog.get_logger()


class Worker:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        worker_id: str = "inline:main",
        capabilities: frozenset[Capability] = DEFAULT_CAPABILITIES,
        concurrency: int = 2,
        poll_seconds: float = 1.0,
        lease_seconds: int = 60,
        job_timeout_seconds: float = 3600,
        event_bus: EventBus | None = None,
        kek: KekProvider | None = None,
        allow_fake: bool = False,
        storage_root: Path | None = None,
        excluded_types: Callable[[], Awaitable[frozenset[str]]] | None = None,
        fallback_types: frozenset[str] = frozenset(),
        fallback_from: str | None = None,
    ) -> None:
        self._event_bus = event_bus
        self._storage_root = storage_root
        # F6: tipos que o inline deixa para o agente quando ele está online (ver agent/presence.py).
        self._excluded_types = excluded_types
        # F6-T03b: jobs de `fallback_types` que o backend `fallback_from` recusou (teto ou falhas)
        # rodam aqui mesmo com o tipo excluído para o backend normal.
        self._fallback_types = fallback_types
        self._fallback_from = fallback_from
        self._kek = kek
        self._allow_fake = allow_fake
        self._session_factory = session_factory
        self._worker_id = worker_id
        self._capabilities = set(capabilities)
        self._concurrency = concurrency
        self._poll_seconds = poll_seconds
        self._lease_seconds = lease_seconds
        self._job_timeout = job_timeout_seconds
        # Transbordo para a reserva de LLM quando o limite local do principal estoura.
        self._overflow = ReserveOverflow(kek or kek_from_env(""), allow_fake=allow_fake)
        self._overflowed: dict[uuid.UUID, str] = {}
        self._stopping = asyncio.Event()
        self._tasks: set[asyncio.Task[None]] = set()

    async def run(self) -> None:
        """Laço principal: enquanto não houver pedido de parada, reserva e executa jobs."""
        failures = 0
        while not self._stopping.is_set():
            if len(self._tasks) >= self._concurrency:
                await asyncio.wait(
                    self._tasks, timeout=self._poll_seconds, return_when=asyncio.FIRST_COMPLETED
                )
                continue
            try:
                job = await self._reserve_one()
            except Exception:
                # Erro transitório de banco (ex.: "database is locked") não pode matar o worker:
                # registra, espera com backoff e tenta de novo.
                failures += 1
                log.error("worker_reserve_failed", failures=failures, exc_info=True)
                await self._sleep(min(self._poll_seconds * failures, MAX_BACKOFF_SECONDS))
                continue
            failures = 0
            if job is None:
                await self._sleep(self._poll_seconds)
                continue
            if self._stopping.is_set():
                # Parada pedida enquanto reservava: devolve o job e a tentativa, sem executá-lo.
                self._overflowed.pop(job.id, None)
                await self._release(job.id)
                break
            task = asyncio.create_task(self._execute(job))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def stop(self, *, grace_seconds: float = 30) -> None:
        """Para de reservar; espera as tarefas em andamento até `grace_seconds`.

        As que não terminam são canceladas e devolvem o job à fila sem gastar a tentativa.
        """
        self._stopping.set()
        if not self._tasks:
            return
        _done, pending = await asyncio.wait(self._tasks, timeout=grace_seconds)
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

    async def _sleep(self, seconds: float) -> None:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._stopping.wait(), timeout=seconds)

    async def _reserve_one(self) -> Job | None:
        excluded = await self._excluded_types() if self._excluded_types else frozenset()
        capabilities = {Capability(c) for c in self._capabilities}
        async with self._session_factory() as session:
            job = await reserve(
                session,
                self._worker_id,
                capabilities,
                now=utcnow(),
                lease_seconds=self._lease_seconds,
                overflow=self._overflow,
                overflowed=self._overflowed,
                exclude_types=excluded,
            )
            if job is None and excluded and self._fallback_from and self._fallback_types:
                job = await reserve(
                    session,
                    self._worker_id,
                    capabilities,
                    now=utcnow(),
                    lease_seconds=self._lease_seconds,
                    job_types=self._fallback_types,
                    only_excluded_by=self._fallback_from,
                )
            await session.commit()
        if job is not None:
            self._announce(job)
        return job

    def _announce(self, job: Job) -> None:
        """Publica `job.updated` a cada transição do job (leased, succeeded, retry, dead...)."""
        if self._event_bus is None:
            return
        self._event_bus.publish(
            "job.updated",
            {
                "job_id": str(job.id),
                "type": job.type,
                "status": job.status,
                "progress": float(job.progress or 0),
                "project_id": str(job.project_id) if job.project_id else None,
            },
            project_id=job.project_id,
        )

    async def _finish(self, action: Callable[[AsyncSession], Awaitable[Job]]) -> Job:
        async with self._session_factory() as session:
            job = await action(session)
            await session.commit()
            return job

    async def _execute(self, job: Job) -> None:
        job_id: uuid.UUID = job.id
        job_type: str = job.type
        job_project: uuid.UUID | None = job.project_id
        payload: dict[str, Any] = dict(job.payload or {})
        heartbeat = asyncio.create_task(self._heartbeat(job_id))
        # Contexto desta tarefa: o handler usa só a reserva autorizada (ver ReserveOverflow).
        forced_reserve.set(self._overflowed.pop(job_id, None))
        try:
            handler = get_handler(job_type)
            if handler is None:
                raise PermanentError("jobs.unknown_type", f"sem handler para {job_type!r}")
            ctx = JobContext(
                job_id,
                job_type,
                self._worker_id,
                self._session_factory,
                project_id=job_project,
                event_bus=self._event_bus,
                kek=self._kek,
                allow_fake=self._allow_fake,
                storage_root=self._storage_root,
            )
            async with asyncio.timeout(self._job_timeout):
                result = await handler(ctx, payload)
            done = await self._finish(
                lambda s: complete(s, job_id, self._worker_id, result, now=utcnow())
            )
            self._announce(done)
        except asyncio.CancelledError:
            await self._release(job_id)
            raise
        except DomainError as exc:
            if exc.code == LEASE_LOST:
                # Perdeu o lease (ex.: outro processo assumiu): nada a fazer aqui.
                return
            # Outro DomainError vem do handler (regra de negócio violada): é determinístico, então
            # falha de vez com o código real, em vez de ficar preso até o lease expirar.
            await self._fail(job_id, PermanentError(exc.code, exc.title))
        except Exception as exc:
            # Classificação (permanente, retry ou dead) fica em fail_job.
            await self._fail(job_id, exc)
        finally:
            heartbeat.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await heartbeat

    async def _fail(self, job_id: uuid.UUID, exc: Exception) -> None:
        async with self._session_factory() as session:
            failed = await fail_job(session, job_id, self._worker_id, exc, now=utcnow())
            production = None
            if failed.status in (JobStatus.FAILED.value, JobStatus.DEAD.value):
                # Só na falha definitiva (não a cada tentativa): tira a produção de
                # SCRIPTING/PRODUCING/... para a ação `retry` ficar disponível.
                production = await fail_for_job(
                    session,
                    project_id=failed.project_id,
                    job_type=failed.type,
                    payload=failed.payload,
                    now=utcnow(),
                )
            await session.commit()
        self._announce(failed)
        if production is not None and self._event_bus is not None and failed.project_id:
            publish_updated(self._event_bus, failed.project_id, production)

    async def _heartbeat(self, job_id: uuid.UUID) -> None:
        interval = max(0.05, self._lease_seconds / 3)
        while True:
            await asyncio.sleep(interval)
            try:
                await self._finish(
                    lambda s: extend_lease(
                        s, job_id, self._worker_id, now=utcnow(), lease_seconds=self._lease_seconds
                    )
                )
            except DomainError:
                return  # lease perdido: o handler continua, mas não renova mais
            except Exception:
                # Falha transitória ao renovar: tenta de novo no próximo ciclo. Se o heartbeat
                # morresse aqui, o lease expiraria e o job rodaria duas vezes.
                log.warning("worker_heartbeat_failed", job_id=str(job_id), exc_info=True)

    async def _release(self, job_id: uuid.UUID) -> None:
        """Parada graciosa: devolve o job à fila e desfaz a tentativa reservada."""
        async with self._session_factory() as session:
            await session.execute(
                update(Job)
                .where(
                    Job.id == job_id,
                    Job.status == JobStatus.LEASED.value,
                    Job.lease_owner == self._worker_id,
                )
                .values(
                    status=JobStatus.QUEUED.value,
                    lease_owner=None,
                    lease_expires_at=None,
                    attempts=Job.attempts - 1,
                )
                .execution_options(synchronize_session=False)
            )
            await session.commit()
