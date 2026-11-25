"""Segmento entregue ao agente: preparo no lease, conferência no `complete` (F6-T01b, passos 3 e 4).

O servidor prepara o segmento (`prepare_segment`), põe os insumos na área de troca `render/` e
entrega URLs pré-assinadas. O agente nunca recebe credencial AWS. Na volta, o servidor baixa a
saída, confere o hash e os quadros e só então grava o segmento localmente (`finalize_segment`).
"""

import re
import uuid
from dataclasses import dataclass
from typing import Any, Final

import structlog
from fastapi import Request
from sqlalchemy import update

from autochannel.agent.presence import ONLINE_HEARTBEAT_EVERY_S
from autochannel.api.events import EventBus
from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import complete, fail_job
from autochannel.jobs.registry import JobContext
from autochannel.jobs.types import JobStatus
from autochannel.pipeline.productions import fail_for_job, publish_updated
from autochannel.pipeline.render_segments import (
    CachedSegment,
    SegmentPlan,
    prepare_segment,
    remote_args,
)
from autochannel.storage.transfer import TransferStore, transfer_key

SEGMENT_TYPE: Final = "render.segment"
URL_EXPIRES_S: Final = 900  # validade das URLs entregues ao agente (ficha F6-T01b)
OUTPUT_NAME: Final = "output.mp4"
EXPECT_KEY: Final = "expect"  # onde o lease guarda o esperado em `job.result` até o complete
WORKER_PREFIX: Final = "agent:"
EXTENSION_RE: Final = re.compile(r"^\.[a-z0-9]{1,8}$")
log = structlog.get_logger()


@dataclass(frozen=True)
class SegmentExpect:
    """O que o servidor espera de volta: decidido no lease, conferido no complete."""

    segment_hash: str
    frame_count: int
    output_key: str
    keys: tuple[str, ...]  # todos os objetos do job, para apagar ao fim

    def to_json(self) -> dict[str, Any]:
        return {
            "segment_hash": self.segment_hash,
            "frame_count": self.frame_count,
            "output_key": self.output_key,
            "keys": list(self.keys),
        }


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


def expected_of(job: Job) -> SegmentExpect:
    raw = (job.result or {}).get(EXPECT_KEY)
    if not isinstance(raw, dict):
        raise DomainError(
            code="agent.not_prepared",
            title="O job não foi preparado para o agente",
            status=409,
        )
    return SegmentExpect(
        segment_hash=str(raw["segment_hash"]),
        frame_count=int(raw["frame_count"]),
        output_key=str(raw["output_key"]),
        keys=tuple(str(key) for key in raw["keys"]),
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


async def delete_objects(transfer: TransferStore, keys: tuple[str, ...]) -> None:
    """Limpeza da área de troca. Falha aqui não desfaz nada: o lifecycle é a rede de segurança."""
    for key in keys:
        try:
            await transfer.delete(key)
        except Exception:
            log.warning("agent_transfer_cleanup_failed", key=key, exc_info=True)


async def _remember_expect(
    request: Request, job_id: uuid.UUID, worker_id: str, expect: SegmentExpect
) -> None:
    factory = request.app.state.session_factory
    async with factory() as session:
        await session.execute(
            update(Job)
            .where(Job.id == job_id, Job.lease_owner == worker_id)
            .values(result={EXPECT_KEY: expect.to_json()})
            .execution_options(synchronize_session=False)
        )
        await session.commit()


def _clip_extension(plan: SegmentPlan) -> str:
    suffix = plan.clip_path.suffix.lower()
    return suffix if EXTENSION_RE.match(suffix) else ".bin"


async def stage_segment(
    request: Request, job: Job, plan: SegmentPlan, worker_id: str, transfer: TransferStore
) -> dict[str, Any]:
    """Põe os insumos na área de troca e devolve o lease completo (args, URLs e esperado)."""
    project_id = plan.project_id
    job_id = job.id
    input0 = transfer_key(project_id, job_id, f"input0{_clip_extension(plan)}")
    await transfer.upload(plan.clip_path, input0)
    inputs: list[dict[str, str]] = [
        {"name": "input0", "url": await transfer.presign_get(input0, expires_s=URL_EXPIRES_S)}
    ]
    keys = [input0]
    if plan.ass_text is not None:
        input1 = transfer_key(project_id, job_id, "input1.ass")
        staging = request.app.state.storage_root / "agent-staging"
        staging.mkdir(parents=True, exist_ok=True)
        ass_file = staging / f"{job_id}-input1.ass"
        ass_file.write_text(plan.ass_text, encoding="utf-8")
        try:
            await transfer.upload(ass_file, input1)
        finally:
            ass_file.unlink(missing_ok=True)
        inputs.append(
            {"name": "input1", "url": await transfer.presign_get(input1, expires_s=URL_EXPIRES_S)}
        )
        keys.append(input1)
    output_key = transfer_key(project_id, job_id, OUTPUT_NAME)
    keys.append(output_key)
    expect = SegmentExpect(
        segment_hash=plan.digest,
        frame_count=plan.spec.frame_count,
        output_key=output_key,
        keys=tuple(keys),
    )
    await _remember_expect(request, job_id, worker_id, expect)
    return {
        "job_id": str(job_id),
        "type": SEGMENT_TYPE,
        "heartbeat_every_s": ONLINE_HEARTBEAT_EVERY_S,
        "args": remote_args(plan),
        "inputs": inputs,
        "output": {
            "url": await transfer.presign_put(output_key, expires_s=URL_EXPIRES_S),
            "key": output_key,
        },
        "expect": {"frame_count": expect.frame_count, "segment_hash": expect.segment_hash},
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
