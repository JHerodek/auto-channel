"""`POST /api/v1/render/callback`: o Lambda conclui um segmento (F6-T03b).

Só no `hybrid` (senão 404). Não tem sessão nem token de instância: a proteção é o HMAC com o
segredo do Lambda, com janela de 300 s. O job precisa estar `leased` por `lambda:main`.
Repetir um sucesso já aceito devolve 200 sem duplicar nem cobrar de novo.
"""

import time
import uuid
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from autochannel.agent.signing import SIGNATURE_HEADER, TIMESTAMP_HEADER, verify
from autochannel.api.agents.finish import CompleteIn, accept_output
from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import fail_job
from autochannel.jobs.types import JobStatus
from autochannel.usage.service import record_usage

router = APIRouter(prefix="/render")
LAMBDA_WORKER = "lambda:main"
LAMBDA_MEMORY_GB = Decimal("3")  # 3072 MB (ARQUITETURA §4.4 item 9)


class CallbackIn(BaseModel):
    job_id: uuid.UUID
    status: Literal["ok", "error"]
    segment_hash: str | None = Field(default=None, max_length=128)
    frame_count: int | None = Field(default=None, ge=1)
    sha256: str | None = Field(default=None, min_length=64, max_length=64)
    size_bytes: int | None = Field(default=None, ge=1)
    output_key: str | None = Field(default=None, max_length=512)
    duration_ms: int = Field(default=0, ge=0)
    message: str = Field(default="", max_length=500)


def _verify(request: Request, raw: bytes, job_id: uuid.UUID) -> None:
    secret: str = request.app.state.lambda_callback_secret
    if not secret:
        raise DomainError(
            code="render.callback_disabled", title="Callback não configurado", status=503
        )
    try:
        ts = int(request.headers.get(TIMESTAMP_HEADER, ""))
    except ValueError as exc:
        raise DomainError(
            code="render.bad_signature", title="Assinatura inválida", status=401
        ) from exc
    ok = verify(
        secret.encode(),
        ts=ts,
        job_id=str(job_id),
        body=raw,
        signature=request.headers.get(SIGNATURE_HEADER, ""),
        now=int(time.time()),
    )
    if not ok:
        raise DomainError(code="render.bad_signature", title="Assinatura inválida", status=401)


@router.post("/callback")
async def lambda_callback(request: Request) -> dict[str, Any]:
    if request.app.state.deploy_profile != "hybrid":
        raise DomainError(code="render.callback_disabled", title="Não disponível", status=404)
    raw = await request.body()
    body = CallbackIn.model_validate_json(raw)
    _verify(request, raw, body.job_id)

    factory = request.app.state.session_factory
    async with factory() as session:
        job: Job | None = await session.get(Job, body.job_id)
    if job is None:
        raise DomainError(code="jobs.lease_lost", title="O job não está com o Lambda", status=409)
    if job.status == JobStatus.SUCCEEDED.value and job.worker_id == LAMBDA_WORKER:
        return {"status": "ok", "duplicate": True}
    if job.status != JobStatus.LEASED.value or job.lease_owner != LAMBDA_WORKER:
        raise DomainError(code="jobs.lease_lost", title="O job não está com o Lambda", status=409)

    if body.status == "error":
        async with factory() as session:
            await fail_job(
                session, body.job_id, LAMBDA_WORKER, RuntimeError(body.message), now=utcnow()
            )
            await session.commit()
        return {"status": "failed"}

    missing = [
        name
        for name in ("segment_hash", "frame_count", "sha256", "size_bytes", "output_key")
        if getattr(body, name) is None
    ]
    if missing:
        raise DomainError(
            code="render.callback_incomplete",
            title="Callback incompleto",
            status=422,
            detail=", ".join(missing),
        )
    complete_body = CompleteIn(
        segment_hash=body.segment_hash or "",
        frame_count=body.frame_count or 0,
        sha256=body.sha256 or "",
        size_bytes=body.size_bytes or 0,
        output_key=body.output_key or "",
    )
    await accept_output(request, job, LAMBDA_WORKER, complete_body)
    await _record_gb_s(request, job, body.duration_ms)
    return {"status": "ok"}


async def _record_gb_s(request: Request, job: Job, duration_ms: int) -> None:
    if job.project_id is None:
        return
    quantity = LAMBDA_MEMORY_GB * Decimal(duration_ms) / Decimal(1000)
    factory = request.app.state.session_factory
    async with factory() as session:
        await record_usage(
            session,
            project_id=job.project_id,
            provider="lambda",
            metric="lambda_gb_s",
            quantity=quantity,
            cost_usd=Decimal("0"),
            job_id=job.id,
            occurred_on=date.today(),
        )
        await session.commit()
