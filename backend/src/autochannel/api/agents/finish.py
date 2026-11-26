"""`complete` e `fail` assinados do agente (F6-T01b).

Ordem de checagem: agente -> dono do lease -> assinatura -> chave de saída -> segmento esperado ->
download e conferência de quadros e SHA-256 -> `finalize_segment` -> `complete`. Repetir um
`complete` já aceito devolve 200 sem duplicar.
"""

import asyncio
import hashlib
import time
import uuid
from contextlib import suppress
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from autochannel.agent.auth import open_signing_key
from autochannel.agent.signing import SIGNATURE_HEADER, TIMESTAMP_HEADER, verify
from autochannel.api.agents.deps import AgentDep
from autochannel.api.agents.remote_io import OUTPUT_NAME, _clip_name
from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.render_agent import RenderAgent
from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.queue import complete, fail_job
from autochannel.jobs.registry import JobContext
from autochannel.jobs.types import JobStatus
from autochannel.pipeline.render_segments import SegmentPlan, finalize_segment, prepare_segment
from autochannel.render.ffmpeg.segment import count_frames
from autochannel.storage.transfer import TransferStore, transfer_key

router = APIRouter(prefix="/agents")
_SHA_CHUNK = 1024 * 1024


class CompleteIn(BaseModel):
    segment_hash: str = Field(min_length=8, max_length=128)
    frame_count: int = Field(ge=1)
    sha256: str = Field(min_length=64, max_length=64)
    size_bytes: int = Field(ge=1)
    output_key: str = Field(max_length=512)


class FailIn(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    message: str = Field(default="", max_length=500)
    retryable: bool = True


def _ctx(request: Request, job: Job) -> JobContext:
    return JobContext(
        job_id=job.id,
        job_type=job.type,
        worker_id=f"agent:{job.lease_owner}",
        session_factory=request.app.state.session_factory,
        project_id=job.project_id,
        storage_root=request.app.state.storage_root,
    )


def _transfer(request: Request) -> TransferStore:
    transfer: TransferStore | None = request.app.state.transfer_store
    if transfer is None:
        raise DomainError(code="agents.disabled", title="Agentes indisponíveis", status=404)
    return transfer


async def _check_signature(
    request: Request, agent: RenderAgent, job_id: uuid.UUID, raw: bytes
) -> None:
    """Assinatura HMAC com janela de 300 s. Falha: 401 e o job continua como estava."""
    try:
        ts = int(request.headers.get(TIMESTAMP_HEADER, ""))
    except ValueError as exc:
        raise DomainError(
            code="agent.bad_signature", title="Assinatura inválida", status=401
        ) from exc
    signature = request.headers.get(SIGNATURE_HEADER, "")
    if agent.signing_key_enc is None or agent.signing_key_dek is None:
        raise DomainError(code="agent.bad_signature", title="Assinatura inválida", status=401)
    key = open_signing_key(
        agent.id,
        agent.signing_key_enc,
        agent.signing_key_dek,
        request.app.state.kek.get(1),
    )
    if not verify(
        key, ts=ts, job_id=str(job_id), body=raw, signature=signature, now=int(time.time())
    ):
        raise DomainError(code="agent.bad_signature", title="Assinatura inválida", status=401)


async def _owned_leased_job(request: Request, agent: RenderAgent, job_id: uuid.UUID) -> Job:
    worker_id = f"agent:{agent.name}"
    factory = request.app.state.session_factory
    async with factory() as session:
        job: Job | None = await session.get(Job, job_id)
    if job is None or job.status != JobStatus.LEASED.value or job.lease_owner != worker_id:
        raise DomainError(code="jobs.lease_lost", title="O job não está mais reservado", status=409)
    return job


@router.post("/jobs/{job_id}/complete")
async def complete_job(job_id: uuid.UUID, request: Request, agent: AgentDep) -> dict[str, Any]:
    raw = await request.body()
    await _check_signature(request, agent, job_id, raw)
    body = CompleteIn.model_validate_json(raw)
    worker_id = f"agent:{agent.name}"
    if await _already_succeeded(request, agent, job_id, body):
        return {"status": "ok"}
    job = await _owned_leased_job(request, agent, job_id)
    await accept_output(request, job, worker_id, body)
    return {"status": "ok"}


def _input_keys(plan: SegmentPlan, job_id: uuid.UUID) -> list[str]:
    project_id = plan.project_id
    names = [_clip_name(plan.clip_path), "input1.ass"]
    return [transfer_key(project_id, job_id, name) for name in names]


async def _cleanup(transfer: TransferStore, keys: list[str]) -> None:
    for key in keys:
        with suppress(Exception):  # limpeza best-effort; o lifecycle de 1 dia é a rede
            await transfer.delete(key)
            pass


@router.post("/jobs/{job_id}/fail")
async def fail_agent_job(job_id: uuid.UUID, request: Request, agent: AgentDep) -> dict[str, str]:
    raw = await request.body()
    await _check_signature(request, agent, job_id, raw)
    body = FailIn.model_validate_json(raw)
    await _owned_leased_job(request, agent, job_id)
    exc: Exception = (
        RuntimeError(f"{body.code}: {body.message}")
        if body.retryable
        else PermanentError(body.code, body.message)
    )
    factory = request.app.state.session_factory
    async with factory() as session:
        await fail_job(session, job_id, f"agent:{agent.name}", exc, now=utcnow())
        await session.commit()
    return {"status": "failed"}


async def _already_succeeded(
    request: Request, agent: RenderAgent, job_id: uuid.UUID, body: CompleteIn
) -> bool:
    """Repetição do mesmo `complete` (assinado e já aceito): 200 sem duplicar."""
    factory = request.app.state.session_factory
    async with factory() as session:
        job: Job | None = await session.get(Job, job_id)
    if job is None or job.status != JobStatus.SUCCEEDED.value:
        return False
    if job.worker_id != f"agent:{agent.name}":
        return False
    result = job.result or {}
    return result.get("segment_hash") == body.segment_hash and result.get("sha256") == body.sha256


async def accept_output(request: Request, job: Job, worker_id: str, body: CompleteIn) -> None:
    """Confere a saída, grava o segmento e conclui o job. Usado pelo `complete` e pelo callback."""
    job_id = job.id
    transfer = _transfer(request)
    if job.project_id is None:
        raise DomainError(code="agent.output_mismatch", title="Job sem projeto", status=422)
    expected_key = transfer_key(job.project_id, job_id, OUTPUT_NAME)
    if body.output_key != expected_key:
        raise DomainError(code="agent.output_mismatch", title="Saída fora do job", status=422)

    ctx = _ctx(request, job)
    plan = await prepare_segment(ctx, job.payload)
    if body.segment_hash != plan.digest or body.frame_count != plan.frame_count:
        raise DomainError(code="agent.output_mismatch", title="Segmento não confere", status=422)
    info = await transfer.head(body.output_key)
    if info is None or info.size_bytes != body.size_bytes:
        raise DomainError(
            code="agent.output_mismatch", title="Saída ausente ou tamanho diferente", status=422
        )

    storage_root: Path = request.app.state.storage_root
    await asyncio.to_thread(storage_root.mkdir, parents=True, exist_ok=True)
    tmp = storage_root / f"remote-{job_id.hex}.mp4"
    try:
        await transfer.download(body.output_key, tmp)
        digest = hashlib.sha256()
        with tmp.open("rb") as reader:
            for chunk in iter(lambda: reader.read(_SHA_CHUNK), b""):
                digest.update(chunk)
        if digest.hexdigest() != body.sha256:
            raise DomainError(code="agent.output_mismatch", title="SHA-256 não confere", status=422)
        if await count_frames(tmp) != body.frame_count:
            raise DomainError(
                code="agent.output_mismatch", title="Quadros não conferem", status=422
            )
        await finalize_segment(ctx, plan, tmp)
    finally:
        await asyncio.to_thread(tmp.unlink, True)

    factory = request.app.state.session_factory
    async with factory() as session:
        await complete(
            session,
            job_id,
            worker_id,
            {"segment_hash": plan.digest, "frame_count": plan.frame_count, "sha256": body.sha256},
            now=utcnow(),
        )
        await session.commit()
    await _cleanup(transfer, [body.output_key, *_input_keys(plan, job_id)])
