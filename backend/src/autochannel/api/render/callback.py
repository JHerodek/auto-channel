"""`POST /api/v1/render/callback`: volta assinada do Lambda (F6-T03b, passo 4).

Ordem: tamanho do corpo → `job_id` do corpo (entra na assinatura) → HMAC sobre o corpo cru, antes
de qualquer validação → parse → trava do job → estado (leased pelo Lambda) → confere e grava →
uso em GB-s na mesma transação do `complete`. Idempotente: repetir um `ok` devolve 200 sem gravar
de novo. Isenta de token e de login só pelo caminho exato (api/security.py, api/auth/guard.py).
"""

import json
import time
import uuid
from decimal import Decimal
from typing import Final, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.agent.signing import SIGNATURE_HEADER, TIMESTAMP_HEADER, verify
from autochannel.api.agents.router import require_hybrid
from autochannel.api.agents.segments import segment_context, transfer_of
from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import RetryableError
from autochannel.jobs.queue import complete, fail_job
from autochannel.jobs.types import JobStatus
from autochannel.render.backends.lambda_backend import (
    FALLBACK_AFTER_FAILURES,
    LAMBDA_MEMORY_MB,
    announce,
    mark_inline,
    publish_fallback,
)
from autochannel.render.backends.remote_io import (
    SEGMENT_TYPE,
    check_expected,
    complete_lock,
    delete_objects,
    expected_of,
    ingest_output,
)
from autochannel.render.backends.routing import LAMBDA_METRIC, LAMBDA_PROVIDER, LAMBDA_WORKER_ID
from autochannel.usage.service import record_usage

CALLBACK_PATH: Final = "/api/v1/render/callback"
MAX_BODY_BYTES: Final = 16_384
CODE_RE: Final = r"^[a-z0-9_.]{1,64}$"
GB_S_QUANTUM: Final = Decimal("0.0001")

router = APIRouter(prefix="/render", tags=["render"], dependencies=[Depends(require_hybrid)])


class CallbackIn(BaseModel):
    job_id: uuid.UUID
    status: Literal["ok", "error"]
    frame_count: int | None = Field(default=None, ge=1, le=10_000_000)
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    size_bytes: int | None = Field(default=None, ge=1)
    output_key: str | None = Field(default=None, max_length=512)
    duration_ms: int = Field(default=0, ge=0, le=900_000)  # teto do Lambda: 15 min
    code: str = Field(default="render.lambda_failed", pattern=CODE_RE)
    message: str = Field(default="", max_length=500)


def gb_s_of(duration_ms: int, memory_mb: int = LAMBDA_MEMORY_MB) -> Decimal:
    """GB-s de uma invocação: memória em GB vezes segundos (3072 MB x 12 s = 36 GB-s)."""
    gigabytes = Decimal(memory_mb) / Decimal(1024)
    return (gigabytes * Decimal(duration_ms) / Decimal(1000)).quantize(GB_S_QUANTUM)


def _bad_signature() -> DomainError:
    return DomainError(code="render.bad_signature", title="Assinatura inválida", status=401)


def _peek_job_id(raw: bytes) -> uuid.UUID:
    """Só o `job_id` do corpo, para ele entrar na assinatura. O resto é validado depois dela."""
    try:
        return uuid.UUID(str(json.loads(raw)["job_id"]))
    except (ValueError, KeyError, TypeError) as error:
        raise _bad_signature() from error


def _verify(request: Request, job_id: uuid.UUID, raw: bytes) -> None:
    secret: bytes | None = request.app.state.lambda_callback_secret
    if not secret:  # sem segredo configurado a rota fecha tudo
        raise _bad_signature()
    try:
        ts = int(request.headers.get(TIMESTAMP_HEADER, ""))
    except ValueError as error:
        raise _bad_signature() from error
    signature = request.headers.get(SIGNATURE_HEADER, "")
    if not verify(
        secret, ts=ts, job_id=str(job_id), body=raw, signature=signature, now=int(time.time())
    ):
        raise _bad_signature()


def _parse(raw: bytes) -> CallbackIn:
    try:
        return CallbackIn.model_validate(json.loads(raw))
    except (ValidationError, ValueError) as error:
        raise DomainError(code="agent.invalid_body", title="Corpo inválido", status=422) from error


async def _load(request: Request, job_id: uuid.UUID) -> Job:
    async with request.app.state.session_factory() as session:
        job = await session.get(Job, job_id)
        await session.commit()
    if job is None or job.type != SEGMENT_TYPE or job.worker_id != LAMBDA_WORKER_ID:
        raise DomainError(code="jobs.not_found", title="Job não encontrado", status=404)
    loaded: Job = job
    return loaded


def _lease_lost() -> DomainError:
    return DomainError(
        code="jobs.lease_lost",
        title="O job não está mais reservado pelo Lambda",
        status=409,
    )


async def _record_usage(session: AsyncSession, job: Job, duration_ms: int) -> None:
    if job.project_id is None or duration_ms <= 0:
        return
    await record_usage(
        session,
        project_id=job.project_id,
        provider=LAMBDA_PROVIDER,
        metric=LAMBDA_METRIC,
        quantity=gb_s_of(duration_ms),
        cost_usd=Decimal("0"),
        job_id=job.id,
        occurred_on=utcnow().date(),
    )


async def _succeed(request: Request, job: Job, body: CallbackIn) -> dict[str, str]:
    """`ok`: confere a saída, grava o segmento e registra o uso, sob a trava do job."""
    expect = expected_of(job)
    if body.frame_count is None or body.sha256 is None or body.size_bytes is None:
        raise DomainError(
            code="render.callback_incomplete", title="Callback incompleto", status=422
        )
    if body.output_key is None:
        raise DomainError(
            code="render.callback_incomplete", title="Callback incompleto", status=422
        )
    check_expected(
        expect,
        segment_hash=expect.segment_hash,
        frame_count=body.frame_count,
        output_key=body.output_key,
    )
    ctx = segment_context(request, job, LAMBDA_WORKER_ID)
    transfer = transfer_of(request)
    result = await ingest_output(
        ctx,
        transfer,
        expect,
        dict(job.payload or {}),
        sha256=body.sha256,
        size_bytes=body.size_bytes,
        frame_count=body.frame_count,
    )
    async with request.app.state.session_factory() as session:
        done = await complete(session, job.id, LAMBDA_WORKER_ID, result, now=utcnow())
        await _record_usage(session, job, body.duration_ms)
        await session.commit()
    announce(request.app.state.event_bus, done.id, done.type, done.status, done.project_id)
    await delete_objects(transfer, expect.keys)
    return {"status": "completed"}


async def _fail(request: Request, job: Job, body: CallbackIn) -> dict[str, str]:
    """`error`: o custo gasto conta. Da 2ª tentativa o job vai ao inline; senão volta à fila."""
    now = utcnow()
    bus = request.app.state.event_bus
    factory = request.app.state.session_factory
    async with factory() as session:
        # O job é relido nesta sessão: o objeto de `_load` já está fechado e não grava nada.
        current = await session.get(Job, job.id)
        if current is None:
            raise _lease_lost()
        await _record_usage(session, current, body.duration_ms)
        if current.attempts >= FALLBACK_AFTER_FAILURES:
            await mark_inline(session, current, body.code, now=now, refund=False)
            status = "fallback"
        else:
            failed = await fail_job(
                session,
                current.id,
                LAMBDA_WORKER_ID,
                RetryableError(body.code, body.message),
                now=now,
            )
            announce(bus, failed.id, failed.type, failed.status, failed.project_id)
            status = failed.status
        await session.commit()
    if status == "fallback":
        publish_fallback(bus, job, body.code)
    expect = expected_of(job) if (job.result or {}).get("expect") else None
    if expect is not None:
        await delete_objects(transfer_of(request), expect.keys)
    return {"status": status}


async def _read_capped(request: Request, limit: int) -> bytes:
    """Lê o corpo em pedaços e para ao passar do limite: nada grande vai inteiro para a memória."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise DomainError(code="render.callback_too_large", title="Corpo grande demais", status=413)
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            raise DomainError(
                code="render.callback_too_large", title="Corpo grande demais", status=413
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/callback", response_model=None)
async def lambda_callback(request: Request) -> dict[str, str]:
    raw = await _read_capped(request, MAX_BODY_BYTES)
    job_id = _peek_job_id(raw)
    _verify(request, job_id, raw)
    body = _parse(raw)
    async with complete_lock(job_id):
        job = await _load(request, job_id)
        if job.status == JobStatus.SUCCEEDED.value and body.status == "ok":
            if (job.result or {}).get("segment_hash") is None:
                raise _lease_lost()
            return {"status": "already_completed"}
        if job.status != JobStatus.LEASED.value or job.lease_owner != LAMBDA_WORKER_ID:
            raise _lease_lost()
        if body.status == "error":
            return await _fail(request, job, body)
        return await _succeed(request, job, body)
