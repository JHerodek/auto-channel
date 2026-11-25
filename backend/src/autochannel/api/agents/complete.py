"""`complete` e `fail` assinados do agente (F6-T01b, passo 4).

Ordem do `complete`: dono do lease → assinatura HMAC → corpo → hash e quadros do esperado →
objeto de saída (chave e tamanho) → download e conferência do sha256 e dos quadros → recálculo do
segmento e `finalize_segment` → `complete` do job → limpeza da área de troca.
"""

import asyncio
import hashlib
import json
import time
import uuid
import weakref
from pathlib import Path
from typing import Any

import structlog
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, ValidationError

from autochannel.agent.auth import open_signing_key
from autochannel.agent.signing import SIGNATURE_HEADER, TIMESTAMP_HEADER, verify
from autochannel.api.agents.deps import AgentDep
from autochannel.api.agents.router import require_hybrid
from autochannel.api.agents.segments import (
    SEGMENT_TYPE,
    SegmentExpect,
    complete_leased,
    delete_objects,
    expected_of,
    fail_leased,
    segment_context,
    transfer_of,
    worker_id_for,
)
from autochannel.db.models.job import Job
from autochannel.db.models.render_agent import RenderAgent
from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.jobs.types import JobStatus
from autochannel.pipeline.render_segments import CachedSegment, finalize_segment, prepare_segment
from autochannel.render.ffmpeg.segment import count_frames

router = APIRouter(prefix="/agents", tags=["agents"], dependencies=[Depends(require_hybrid)])
log = structlog.get_logger()
UPLOAD_DIR = "agent-upload"
CODE_RE = r"^[a-z0-9_.]{1,64}$"
_COMPLETE_LOCKS: weakref.WeakValueDictionary[uuid.UUID, asyncio.Lock] = (
    weakref.WeakValueDictionary()
)


class CompleteIn(BaseModel):
    segment_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    frame_count: int = Field(ge=1, le=10_000_000)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=1)
    output_key: str = Field(max_length=512)


class FailIn(BaseModel):
    code: str = Field(pattern=CODE_RE)
    message: str = Field(default="", max_length=500)
    retryable: bool


def _parse(model: type[BaseModel], raw: bytes) -> Any:
    try:
        return model.model_validate(json.loads(raw))
    except (ValidationError, ValueError) as error:
        raise DomainError(code="agent.invalid_body", title="Corpo inválido", status=422) from error


def _verify_signature(request: Request, agent: RenderAgent, job_id: uuid.UUID, raw: bytes) -> None:
    """HMAC sobre o corpo cru, antes de qualquer parse (ficha F6-T01b)."""
    bad = DomainError(code="agent.bad_signature", title="Assinatura inválida", status=401)
    if agent.signing_key_enc is None or agent.signing_key_dek is None:
        raise bad
    try:
        ts = int(request.headers.get(TIMESTAMP_HEADER, ""))
    except ValueError as error:
        raise bad from error
    signature = request.headers.get(SIGNATURE_HEADER, "")
    key = open_signing_key(
        agent.signing_key_enc, agent.signing_key_dek, agent.id, request.app.state.kek
    )
    if not verify(
        key, ts=ts, job_id=str(job_id), body=raw, signature=signature, now=int(time.time())
    ):
        raise bad


async def _load_job(request: Request, job_id: uuid.UUID) -> Job:
    async with request.app.state.session_factory() as session:
        job = await session.get(Job, job_id)
        await session.commit()
    if job is None:
        raise DomainError(code="jobs.not_found", title="Job não encontrado", status=404)
    loaded: Job = job
    return loaded


def _owned(job: Job, worker_id: str, statuses: tuple[str, ...]) -> None:
    """O job é do agente e está no estado pedido (leased, ou succeeded para o replay)."""
    lost = DomainError(
        code="jobs.lease_lost",
        title="O job não está mais reservado por este agente",
        status=409,
    )
    if job.type != SEGMENT_TYPE or job.worker_id != worker_id or job.status not in statuses:
        raise lost
    if job.status == JobStatus.LEASED.value and job.lease_owner != worker_id:
        raise lost


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _output_mismatch(detail: str) -> DomainError:
    return DomainError(
        code="agent.output_mismatch",
        title="A saída do agente não confere",
        status=422,
        detail=detail,
    )


def _complete_lock(job_id: uuid.UUID) -> asyncio.Lock:
    """Uma trava por job: dois `complete` concorrentes não ingerem o segmento duas vezes.

    A trava vale dentro do processo único do produto (API, worker e agentes). Quem decide é o
    recheck do estado no banco sob a trava: o primeiro conclui o job, o segundo vê `succeeded`.
    """
    lock = _COMPLETE_LOCKS.get(job_id)
    if lock is None:
        lock = asyncio.Lock()
        _COMPLETE_LOCKS[job_id] = lock
    return lock


def _replayed(job: Job, body: CompleteIn) -> dict[str, str]:
    """Job já concluído: o mesmo segmento devolve 200 sem efeito; outro conteúdo, 409."""
    if (job.result or {}).get("segment_hash") == body.segment_hash:
        return {"status": "already_completed"}
    raise DomainError(code="jobs.lease_lost", title="Job já concluído", status=409)


def _check_expected(job: Job, body: CompleteIn) -> SegmentExpect:
    """Compara o corpo com o que o lease entregou (hash, quadros e chave de saída)."""
    expect = expected_of(job)
    if body.segment_hash != expect.segment_hash or body.frame_count != expect.frame_count:
        raise DomainError(
            code="agent.segment_mismatch",
            title="O segmento não é o que foi entregue",
            status=422,
        )
    if body.output_key != expect.output_key:
        raise _output_mismatch("chave de saída de outro job")
    return expect


async def _ingest(
    request: Request, job: Job, worker_id: str, expect: SegmentExpect, body: CompleteIn
) -> None:
    """Baixa a saída, confere sha256 e quadros e grava o segmento. Chamado sob a trava do job."""
    transfer = transfer_of(request)
    info = await transfer.head(expect.output_key)
    if info is None or info.size_bytes != body.size_bytes:
        raise _output_mismatch("arquivo ausente ou com tamanho diferente")

    storage_root: Path = request.app.state.storage_root
    upload_dir = storage_root / UPLOAD_DIR
    upload_dir.mkdir(parents=True, exist_ok=True)
    local = upload_dir / f"{job.id}-{uuid.uuid4().hex}.mp4"
    try:
        await transfer.download(expect.output_key, local)
        if _sha256(local) != body.sha256:
            raise _output_mismatch("sha256 diferente do enviado")
        if await count_frames(local) != expect.frame_count:
            raise _output_mismatch("quadros diferentes do esperado")
        ctx = segment_context(request, job, worker_id)
        plan = await prepare_segment(ctx, dict(job.payload or {}))
        if isinstance(plan, CachedSegment):
            if plan.digest != expect.segment_hash:
                raise DomainError(code="agent.segment_mismatch", title="Segmento mudou", status=422)
            await complete_leased(
                request, job, worker_id, {"cached": True, "segment_hash": plan.digest}
            )
        else:
            if plan.digest != expect.segment_hash:
                raise DomainError(
                    code="agent.segment_mismatch",
                    title="Os ajustes do render mudaram depois do lease",
                    status=422,
                )
            result = await finalize_segment(ctx, plan, local)
            await complete_leased(request, job, worker_id, result)
    finally:
        local.unlink(missing_ok=True)


@router.post("/jobs/{job_id}/complete")
async def complete_segment(job_id: uuid.UUID, request: Request, agent: AgentDep) -> dict[str, str]:
    raw = await request.body()
    worker_id = worker_id_for(agent.name)
    job = await _load_job(request, job_id)
    _owned(job, worker_id, (JobStatus.LEASED.value, JobStatus.SUCCEEDED.value))
    _verify_signature(request, agent, job_id, raw)
    body = _parse(CompleteIn, raw)
    async with _complete_lock(job_id):
        # Estado lido de novo sob a trava: um `complete` concorrente pode ter concluído o job.
        current = await _load_job(request, job_id)
        if current.status == JobStatus.SUCCEEDED.value:
            return _replayed(current, body)
        _owned(current, worker_id, (JobStatus.LEASED.value,))
        expect = _check_expected(current, body)
        await _ingest(request, current, worker_id, expect, body)
    await delete_objects(transfer_of(request), expect.keys)
    return {"status": "completed"}


@router.post("/jobs/{job_id}/fail")
async def fail_segment(job_id: uuid.UUID, request: Request, agent: AgentDep) -> dict[str, str]:
    raw = await request.body()
    worker_id = worker_id_for(agent.name)
    job = await _load_job(request, job_id)
    _owned(job, worker_id, (JobStatus.LEASED.value,))
    _verify_signature(request, agent, job_id, raw)
    body = _parse(FailIn, raw)
    exc: Exception = (
        RetryableError(body.code, body.message)
        if body.retryable
        else PermanentError(body.code, body.message)
    )
    failed = await fail_leased(request, job_id, worker_id, exc)
    if (job.result or {}).get("expect"):
        await delete_objects(transfer_of(request), expected_of(job).keys)
    return {"status": failed.status}
