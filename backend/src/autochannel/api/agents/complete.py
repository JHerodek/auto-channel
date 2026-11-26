"""`complete` e `fail` assinados do agente (F6-T01b, passo 4).

Ordem do `complete`: dono do lease → assinatura HMAC → corpo → hash e quadros do esperado →
objeto de saída (chave e tamanho) → download e conferência do sha256 e dos quadros → recálculo do
segmento e `finalize_segment` → `complete` do job → limpeza da área de troca.
"""

import json
import time
import uuid
from typing import Any

import structlog
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, ValidationError

from autochannel.agent.auth import open_signing_key
from autochannel.agent.signing import SIGNATURE_HEADER, TIMESTAMP_HEADER, verify
from autochannel.api.agents.deps import AgentDep
from autochannel.api.agents.router import require_hybrid
from autochannel.api.agents.segments import (
    complete_leased,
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
from autochannel.render.backends.remote_io import (
    SEGMENT_TYPE,
    SegmentExpect,
    check_expected,
    complete_lock,
    delete_objects,
    expected_of,
    ingest_output,
)

router = APIRouter(prefix="/agents", tags=["agents"], dependencies=[Depends(require_hybrid)])
log = structlog.get_logger()
UPLOAD_DIR = "agent-upload"
CODE_RE = r"^[a-z0-9_.]{1,64}$"


class CompleteIn(BaseModel):
    segment_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    frame_count: int = Field(ge=1, le=10_000_000)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=1, le=200 * 1024 * 1024)  # teto de saída: 200 MB (Lambda e agente)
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


def _replayed(job: Job, body: CompleteIn) -> dict[str, str]:
    """Job já concluído: o mesmo segmento devolve 200 sem efeito; outro conteúdo, 409."""
    if (job.result or {}).get("segment_hash") == body.segment_hash:
        return {"status": "already_completed"}
    raise DomainError(code="jobs.lease_lost", title="Job já concluído", status=409)


def _check_expected(job: Job, body: CompleteIn) -> SegmentExpect:
    """Compara o corpo com o que o lease entregou (hash, quadros e chave de saída)."""
    expect = expected_of(job)
    check_expected(
        expect,
        segment_hash=body.segment_hash,
        frame_count=body.frame_count,
        output_key=body.output_key,
    )
    return expect


async def _ingest(
    request: Request, job: Job, worker_id: str, expect: SegmentExpect, body: CompleteIn
) -> None:
    """Confere e grava a saída do agente. Chamado sob a trava do job (remote_io.ingest_output)."""
    ctx = segment_context(request, job, worker_id)
    result = await ingest_output(
        ctx,
        transfer_of(request),
        expect,
        dict(job.payload or {}),
        sha256=body.sha256,
        size_bytes=body.size_bytes,
        frame_count=body.frame_count,
    )
    await complete_leased(request, job, worker_id, result)


@router.post("/jobs/{job_id}/complete")
async def complete_segment(job_id: uuid.UUID, request: Request, agent: AgentDep) -> dict[str, str]:
    raw = await request.body()
    worker_id = worker_id_for(agent.name)
    job = await _load_job(request, job_id)
    _owned(job, worker_id, (JobStatus.LEASED.value, JobStatus.SUCCEEDED.value))
    _verify_signature(request, agent, job_id, raw)
    body = _parse(CompleteIn, raw)
    async with complete_lock(job_id):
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
