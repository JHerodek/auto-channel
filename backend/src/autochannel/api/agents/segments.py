"""Segmento entregue ao agente: preparo no lease, conferência no `complete` (F6-T01b, passos 3 e 4).

A montagem da área de troca e a conferência da volta vivem em `render/backends/remote_io.py`,
compartilhadas com o Lambda (F6-T03b). Aqui fica só o que depende de `Request`.
"""

import uuid
from typing import Any, Final

from fastapi import Request

from autochannel.agent.presence import ONLINE_HEARTBEAT_EVERY_S
from autochannel.api.events import EventBus
from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import complete, fail_job
from autochannel.jobs.registry import JobContext
from autochannel.jobs.types import JobStatus
from autochannel.pipeline.productions import fail_for_job, publish_updated
from autochannel.pipeline.render_segments import CachedSegment, prepare_segment
from autochannel.render.backends.remote_io import (
    EXPECT_KEY,
    SEGMENT_TYPE,
    SegmentExpect,
    build_remote_io,
    delete_objects,
    expected_of,
    remember_expect,
)
from autochannel.storage.transfer import TransferStore

WORKER_PREFIX: Final = "agent:"

__all__ = [
    "EXPECT_KEY",
    "SEGMENT_TYPE",
    "SegmentExpect",
    "delete_objects",
    "expected_of",
]


def worker_id_for(agent_name: str) -> str:
    return f"{WORKER_PREFIX}{agent_name}"


def transfer_of(request: Request) -> TransferStore:
    transfer: TransferStore | None = request.app.state.transfer_store
    if transfer is None:
        raise DomainError(
            code="agent.no_transfer",
            title="Área de troca indisponível",
            status=503,
            detail="Sem S3_BUCKET no perfil hybrid, o agente não recebe segmentos.",
        )
    return transfer


def segment_context(request: Request, job: Job, worker_id: str) -> JobContext:
    """Contexto mínimo de um handler, montado como o worker faz (jobs/worker.py)."""
    return JobContext(
        job.id,
        job.type,
        worker_id,
        request.app.state.session_factory,
        project_id=job.project_id,
        event_bus=request.app.state.event_bus,
        kek=request.app.state.kek,
        allow_fake=False,
        storage_root=request.app.state.storage_root,
    )


def announce(event_bus: EventBus | None, job: Job, status: str, progress: float) -> None:
    """`job.updated` depois do commit, como o worker faz."""
    if event_bus is None:
        return
    event_bus.publish(
        "job.updated",
        {
            "job_id": str(job.id),
            "type": job.type,
            "status": status,
            "progress": progress,
            "project_id": str(job.project_id) if job.project_id else None,
        },
        project_id=job.project_id,
    )


async def complete_leased(
    request: Request, job: Job, worker_id: str, result: dict[str, Any]
) -> None:
    factory = request.app.state.session_factory
    async with factory() as session:
        done = await complete(session, job.id, worker_id, result, now=utcnow())
        await session.commit()
    announce(request.app.state.event_bus, done, done.status, 1.0)


async def fail_leased(request: Request, job_id: uuid.UUID, worker_id: str, exc: Exception) -> Job:
    """Falha do job do agente: mesma classificação do worker (`fail_job`) e da produção."""
    factory = request.app.state.session_factory
    bus: EventBus | None = request.app.state.event_bus
    async with factory() as session:
        failed = await fail_job(session, job_id, worker_id, exc, now=utcnow())
        production = None
        if failed.status in (JobStatus.FAILED.value, JobStatus.DEAD.value):
            production = await fail_for_job(
                session,
                project_id=failed.project_id,
                job_type=failed.type,
                payload=failed.payload,
                now=utcnow(),
            )
        await session.commit()
    announce(bus, failed, failed.status, float(failed.progress or 0))
    if production is not None and bus is not None and failed.project_id:
        publish_updated(bus, failed.project_id, production)
    return failed


async def stage_segment(
    request: Request, job: Job, plan: Any, worker_id: str, transfer: TransferStore
) -> dict[str, Any]:
    """Põe os insumos na área de troca e devolve o lease completo (args, URLs e esperado)."""
    io = await build_remote_io(transfer, request.app.state.storage_root, plan, job.id)
    await remember_expect(request.app.state.session_factory, job.id, worker_id, io.expect)
    return {
        "job_id": str(job.id),
        "type": SEGMENT_TYPE,
        "heartbeat_every_s": ONLINE_HEARTBEAT_EVERY_S,
        "args": io.args,
        "inputs": io.inputs,
        "output": {"url": io.output_url, "key": io.output_key},
        "expect": {"frame_count": io.expect.frame_count, "segment_hash": io.expect.segment_hash},
    }


async def prepare_for_lease(
    request: Request, job: Job, worker_id: str, transfer: TransferStore
) -> dict[str, Any] | None:
    """Prepara o job reservado. Devolve o lease, ou None quando o job já foi resolvido aqui.

    Cache: conclui o job e o laço segue. Erro de preparo: falha o job pelo `fail_job` (permanente
    vai para `failed`, o resto volta com atraso) e o laço segue.
    """
    ctx = segment_context(request, job, worker_id)
    try:
        prepared = await prepare_segment(ctx, dict(job.payload or {}))
    except Exception as exc:
        await fail_leased(request, job.id, worker_id, exc)
        return None
    if isinstance(prepared, CachedSegment):
        await complete_leased(
            request, job, worker_id, {"cached": True, "segment_hash": prepared.digest}
        )
        return None
    try:
        return await stage_segment(request, job, prepared, worker_id, transfer)
    except Exception as exc:
        await fail_leased(request, job.id, worker_id, exc)
        return None
