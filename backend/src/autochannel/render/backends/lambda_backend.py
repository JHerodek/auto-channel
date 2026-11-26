"""Despacho assíncrono de `render.segment` ao Lambda (F6-T03b).

`dispatch_once` reserva um segmento como `lambda:main`, monta o evento com URLs pré-assinadas
e chama `invoke` no modo `Event` (assíncrono). O resultado volta pelo callback assinado.
Nenhum evento leva credencial AWS: o Lambda recebe só URLs e o nome do parâmetro do segredo.
"""

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Protocol

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.api.agents.remote_io import build_remote_io
from autochannel.db.models.job import Job
from autochannel.db.models.usage_record import UsageRecord
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.queue import complete, fail_job, reserve
from autochannel.jobs.registry import JobContext
from autochannel.jobs.types import Capability, JobStatus
from autochannel.pipeline.render_segments import SegmentPlan, prepare_segment, record_cached_segment
from autochannel.render.backends.gbs import estimate_gb_s, estimate_seconds, lambda_allowed
from autochannel.storage.transfer import TransferStore

LAMBDA_WORKER = "lambda:main"
JOB_TYPES = frozenset({"render.segment"})
LEASE_SECONDS = 900  # maior que o timeout da função; se ela morrer, o ceifador devolve o job
SECRET_PARAM = "/auto-channel/lambda-callback-secret"  # noqa: S105 - nome do parâmetro SSM, não o segredo


class LambdaClient(Protocol):
    def invoke(self, **kwargs: Any) -> dict[str, Any]: ...


@dataclass(frozen=True)
class LambdaSettings:
    function_name: str
    callback_url: str
    memory_mb: int = 3072
    max_concurrency: int = 5
    monthly_gb_s_cap: float = 300_000.0


async def _spent_gb_s(session: AsyncSession, today: date) -> float:
    start = today.replace(day=1)
    total = await session.scalar(
        select(func.coalesce(func.sum(UsageRecord.quantity), 0)).where(
            UsageRecord.provider == "lambda",
            UsageRecord.metric == "lambda_gb_s",
            UsageRecord.occurred_on >= start,
        )
    )
    return float(total or 0)


async def _in_flight(session: AsyncSession) -> int:
    count = await session.scalar(
        select(func.count())
        .select_from(Job)
        .where(Job.status == JobStatus.LEASED.value, Job.lease_owner == LAMBDA_WORKER)
    )
    return int(count or 0)


def _event(plan: SegmentPlan, job_id: uuid.UUID, io: Any, callback_url: str) -> dict[str, Any]:
    return {
        "job_id": str(job_id),
        "args": io.args,
        "inputs": io.inputs,
        "output": io.output,
        "expect": io.expect,
        "callback": {"url": callback_url, "secret_param": SECRET_PARAM},
    }


async def dispatch_once(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    client: LambdaClient,
    transfer: TransferStore,
    storage_root: Any,
    settings: LambdaSettings,
    now: datetime | None = None,
) -> bool:
    """Despacha no máximo um segmento. `True` = um job foi tratado (despachado ou concluído)."""
    moment = now or datetime.now(UTC)
    async with session_factory() as session:
        if await _in_flight(session) >= settings.max_concurrency:
            return False
        spent = await _spent_gb_s(session, moment.date())
        job = await reserve(
            session,
            LAMBDA_WORKER,
            {Capability.FFMPEG},
            now=moment,
            lease_seconds=LEASE_SECONDS,
            job_types=JOB_TYPES,
        )
        await session.commit()
    if job is None:
        return False

    job_id = job.id
    project_id = job.project_id
    ctx = JobContext(
        job_id=job_id,
        job_type=job.type,
        worker_id=LAMBDA_WORKER,
        session_factory=session_factory,
        project_id=project_id,
        storage_root=storage_root,
    )
    try:
        plan = await prepare_segment(ctx, dict(job.payload))
    except PermanentError as exc:
        await _fail(session_factory, job_id, exc, retryable=False, now=moment)
        return True

    if plan.cached_asset_id is not None:
        await record_cached_segment(ctx, plan)
        async with session_factory() as session:
            await complete(
                session, job_id, LAMBDA_WORKER, {"segment_hash": plan.digest, "cached": True},
                now=moment,
            )  # fmt: skip
            await session.commit()
        return True

    estimate = estimate_gb_s(settings.memory_mb, estimate_seconds(plan.frame_count))
    if not lambda_allowed(spent, estimate, settings.monthly_gb_s_cap):
        # Teto estourado: o job não sai da fila (o worker inline ou o agente pega).
        await _release(session_factory, job_id, moment)
        return False

    io = await build_remote_io(transfer, plan, job_id)
    event = _event(plan, job_id, io, settings.callback_url)
    try:
        response = client.invoke(
            FunctionName=settings.function_name,
            InvocationType="Event",
            Payload=json.dumps(event).encode(),
        )
    except Exception:
        await _fail(
            session_factory, job_id, RuntimeError("lambda.invoke"), retryable=True, now=moment
        )
        return True
    if response.get("StatusCode") != 202:
        await _fail(
            session_factory,
            job_id,
            RuntimeError("lambda.invoke_status"),
            retryable=True,
            now=moment,
        )
    return True


async def _fail(
    session_factory: async_sessionmaker[AsyncSession],
    job_id: uuid.UUID,
    exc: Exception,
    *,
    retryable: bool,
    now: datetime,
) -> None:
    if not retryable:
        exc = PermanentError("render.lambda_setup", str(exc))
    async with session_factory() as session:
        await fail_job(session, job_id, LAMBDA_WORKER, exc, now=now)
        await session.commit()


async def _release(
    session_factory: async_sessionmaker[AsyncSession], job_id: uuid.UUID, now: datetime
) -> None:
    """Devolve o job à fila sem gastar tentativa."""
    async with session_factory() as session:
        job = await session.get(Job, job_id)
        if job is not None and job.status == JobStatus.LEASED.value:
            job.status = JobStatus.QUEUED.value
            job.lease_owner = None
            job.lease_expires_at = None
            job.run_after = now
            job.attempts = max(job.attempts - 1, 0)  # sem gastar tentativa (F0-T14)
        await session.commit()
