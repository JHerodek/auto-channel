"""Despacho assíncrono de `render.segment` ao Lambda (F6-T03b, passos 3 e 5).

`InvocationType="Event"`: o Lambda responde 202 e o job fica `leased` por `LAMBDA_LEASE_SECONDS`
até o callback assinado (api/render/callback.py). O evento leva só URLs pré-assinadas, a URL do
callback e o *nome* do parâmetro SSM (referência para o IaC). Nenhuma credencial AWS entra no
evento, no `job_events` nem no log.

Fallback (passo 5): teto de GB-s estourado para o segmento, ou duas falhas no mesmo job, marcam
`payload.excluded_backends += ["lambda"]` e devolvem o job à fila. O worker inline o pega e emite
`render.backend_fallback`.
"""

import asyncio
import contextlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Final, Protocol

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.api.events import EventBus
from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.jobs.events import record_event
from autochannel.jobs.queue import complete, fail_job, reserve
from autochannel.jobs.registry import JobContext
from autochannel.jobs.types import Capability, JobStatus
from autochannel.pipeline.render_segments import CachedSegment, SegmentPlan, prepare_segment
from autochannel.render.backends.gbs import estimate_gb_s, estimate_seconds, lambda_allowed
from autochannel.render.backends.remote_io import (
    SEGMENT_TYPE,
    build_remote_io,
    delete_objects,
    remember_expect,
)
from autochannel.render.backends.routing import (
    LAMBDA_METRIC,
    LAMBDA_PROVIDER,
    LAMBDA_WORKER_ID,
    count_leased_segments,
    current_route,
)
from autochannel.secrets.kek import KekProvider
from autochannel.settings.schemas import RenderSettings
from autochannel.settings.service import SettingsService
from autochannel.storage.transfer import TransferStore
from autochannel.usage.service import spent_quantity

LAMBDA_MEMORY_MB: Final = 3072
LAMBDA_LEASE_SECONDS: Final = 900  # acima do timeout da função: se ela morrer, o reaper devolve
FALLBACK_AFTER_FAILURES: Final = 2  # tentativas no mesmo job antes de mandar ao inline
FALLBACK_EVENT: Final = "render.backend_fallback"
log = structlog.get_logger()


class LambdaInvoker(Protocol):
    """Cliente do Lambda (`boto3.client("lambda")` em produção; `FakeLambdaClient` nos testes)."""

    def invoke(self, **kwargs: Any) -> dict[str, Any]: ...


@dataclass(frozen=True)
class LambdaTarget:
    function_name: str
    callback_url: str
    secret_param: str  # só o nome de referência para o IaC; o segredo não vai no evento
    memory_mb: int = LAMBDA_MEMORY_MB


def _excluded_with(payload: dict[str, Any] | None) -> dict[str, Any]:
    current = list((payload or {}).get("excluded_backends") or [])
    merged = sorted({*current, "lambda"})
    return {**(payload or {}), "excluded_backends": merged}


async def mark_inline(
    session: AsyncSession, job: Job, reason: str, *, now: datetime, refund: bool
) -> None:
    """Devolve o job à fila marcado para não ir ao Lambda (F6-T03b, passo 5). Sem commit."""
    job.payload = _excluded_with(job.payload)
    job.status = JobStatus.QUEUED.value
    job.lease_owner = None
    job.lease_expires_at = None
    job.run_after = now
    if refund:
        job.attempts = max(job.attempts - 1, 0)
    await record_event(
        session,
        job.id,
        "warning",
        "backend_fallback",
        {"backend": "lambda", "reason": reason},
        now=now,
    )
    await session.flush()


def publish_fallback(bus: EventBus | None, job: Job, reason: str) -> None:
    if bus is None or job.project_id is None:
        return
    bus.publish(
        FALLBACK_EVENT,
        {"job_id": str(job.id), "from": "lambda", "reason": reason},
        project_id=job.project_id,
    )


def announce(
    bus: EventBus | None,
    job_id: uuid.UUID,
    job_type: str,
    status: str,
    project_id: uuid.UUID | None,
) -> None:
    if bus is None:
        return
    bus.publish(
        "job.updated",
        {
            "job_id": str(job_id),
            "type": job_type,
            "status": status,
            "progress": 1.0 if status == JobStatus.SUCCEEDED.value else 0.0,
            "project_id": str(project_id) if project_id else None,
        },
        project_id=project_id,
    )


class LambdaRenderBackend:
    def __init__(
        self,
        *,
        client: LambdaInvoker,
        target: LambdaTarget,
        transfer: TransferStore,
        storage_root: Path,
        session_factory: async_sessionmaker[AsyncSession],
        event_bus: EventBus | None = None,
        kek: KekProvider | None = None,
    ) -> None:
        self._client = client
        self._target = target
        self._transfer = transfer
        self._storage_root = storage_root
        self._sf = session_factory
        self._bus = event_bus
        self._kek = kek

    async def dispatch_once(self, now: datetime) -> bool:
        """Trata no máximo um segmento. Devolve `True` se reservou (e resolveu) um job."""
        async with self._sf() as session:
            values = (await SettingsService(session).resolve_for("render")).values
            render = RenderSettings.model_validate(values)
            spent = float(await spent_quantity(session, LAMBDA_PROVIDER, LAMBDA_METRIC, now.date()))
            in_flight = await count_leased_segments(session, LAMBDA_WORKER_ID)
            await session.commit()
        if spent >= render.lambda_monthly_gb_s or in_flight >= render.lambda_max_concurrency:
            return False

        job = await self._reserve(now)
        if job is None:
            return False
        ctx = JobContext(
            job.id,
            job.type,
            LAMBDA_WORKER_ID,
            self._sf,
            project_id=job.project_id,
            event_bus=self._bus,
            kek=self._kek,
            allow_fake=False,
            storage_root=self._storage_root,
        )
        try:
            prepared = await prepare_segment(ctx, dict(job.payload or {}))
        except Exception as exc:
            await self._fail(job.id, exc, now)
            return True
        if isinstance(prepared, CachedSegment):
            await self._complete_cached(job.id, prepared.digest, now)
            return True
        return await self._send(job, prepared, spent, render, now)

    async def _send(
        self,
        job: Job,
        plan: SegmentPlan,
        spent: float,
        render: RenderSettings,
        now: datetime,
    ) -> bool:
        estimate = estimate_gb_s(self._target.memory_mb, estimate_seconds(plan.spec.frame_count))
        if not lambda_allowed(spent, estimate, render.lambda_monthly_gb_s):
            await self._hand_to_inline(job.id, "render.lambda_cap", refund=True, now=now)
            return True
        io = await build_remote_io(self._transfer, self._storage_root, plan, job.id)
        await remember_expect(self._sf, job.id, LAMBDA_WORKER_ID, io.expect)
        event = {
            "job_id": str(job.id),
            "args": io.args,
            "inputs": io.inputs,
            "output": {"url": io.output_url, "key": io.output_key},
            "expect": {
                "frame_count": io.expect.frame_count,
                "segment_hash": io.expect.segment_hash,
            },
            "callback": {
                "url": self._target.callback_url,
                "secret_param": self._target.secret_param,
            },
        }
        try:
            response = self._client.invoke(
                FunctionName=self._target.function_name,
                InvocationType="Event",
                Payload=json.dumps(event).encode("utf-8"),
            )
            status = response.get("StatusCode")
            if status != 202:
                raise RetryableError(
                    "render.lambda_invoke_status", f"resposta {status}, esperada 202"
                )
        except Exception as exc:
            log.warning("lambda_invoke_failed", job_id=str(job.id), exc_info=True)
            await delete_objects(self._transfer, io.expect.keys)
            await self._fail(job.id, exc, now)
            return True
        async with self._sf() as session:
            await record_event(
                session,
                job.id,
                "info",
                "dispatched_lambda",
                {"function": self._target.function_name, "attempt": job.attempts},
                now=now,
            )
            await session.commit()
        return True

    async def _reserve(self, now: datetime) -> Job | None:
        async with self._sf() as session:
            job = await reserve(
                session,
                LAMBDA_WORKER_ID,
                {Capability.FFMPEG},
                now=now,
                lease_seconds=LAMBDA_LEASE_SECONDS,
                job_types=frozenset({SEGMENT_TYPE}),
                backend="lambda",
            )
            await session.commit()
        return job

    async def _complete_cached(self, job_id: uuid.UUID, digest: str, now: datetime) -> None:
        async with self._sf() as session:
            done = await complete(
                session, job_id, LAMBDA_WORKER_ID, {"cached": True, "segment_hash": digest}, now=now
            )
            await session.commit()
        self._announce(done.id, done.type, done.status, done.project_id)

    async def _fail(self, job_id: uuid.UUID, exc: Exception, now: datetime) -> None:
        """Falha do despacho ou do callback. Da 2ª tentativa em diante, o job passa ao inline."""
        async with self._sf() as session:
            job = await session.get(Job, job_id)
            if job is None:
                await session.commit()
                return
            if not isinstance(exc, PermanentError) and job.attempts >= FALLBACK_AFTER_FAILURES:
                code = getattr(exc, "code", type(exc).__name__)
                await mark_inline(session, job, code, now=now, refund=False)
                await session.commit()
                self._publish_fallback(job, code)
                return
            failed = await fail_job(session, job_id, LAMBDA_WORKER_ID, exc, now=now)
            await session.commit()
        self._announce(failed.id, failed.type, failed.status, failed.project_id)

    async def _hand_to_inline(
        self, job_id: uuid.UUID, reason: str, *, refund: bool, now: datetime
    ) -> None:
        async with self._sf() as session:
            job = await session.get(Job, job_id)
            if job is None:
                await session.commit()
                return
            await mark_inline(session, job, reason, now=now, refund=refund)
            await session.commit()
        publish_fallback(self._bus, job, reason)

    def _publish_fallback(self, job: Job, reason: str) -> None:
        publish_fallback(self._bus, job, reason)

    def _announce(
        self, job_id: uuid.UUID, job_type: str, status: str, project_id: uuid.UUID | None
    ) -> None:
        announce(self._bus, job_id, job_type, status, project_id)


def build_lambda_client() -> LambdaInvoker:
    """Cliente real do Lambda (boto3, só no servidor). Os testes injetam um `FakeLambdaClient`."""
    import boto3

    client: LambdaInvoker = boto3.client("lambda")
    return client


class LambdaDispatcher:
    """Laço do *lifespan* (F6-T03b, passo 3): só despacha quando a rota atual é `lambda`."""

    def __init__(
        self,
        backend: LambdaRenderBackend,
        order: list[str],
        session_factory: async_sessionmaker[AsyncSession],
        *,
        poll_seconds: float = 1.0,
    ) -> None:
        self._backend = backend
        self._order = order
        self._sf = session_factory
        self._poll = poll_seconds
        self._stopping = asyncio.Event()

    async def run(self) -> None:
        while not self._stopping.is_set():
            handled = False
            try:
                if await current_route(self._sf, self._order) == "lambda":
                    handled = await self._backend.dispatch_once(utcnow())
            except Exception:
                log.error("lambda_dispatch_loop_failed", exc_info=True)
            if not handled:
                await self._sleep(self._poll)

    def stop(self) -> None:
        self._stopping.set()

    async def _sleep(self, seconds: float) -> None:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._stopping.wait(), timeout=seconds)
