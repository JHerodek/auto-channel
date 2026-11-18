"""Fila de jobs (leitura para a tela da Fila) e buckets de rate limit (F0-T19)."""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import and_, or_, select

from autochannel.api.deps import SessionDep
from autochannel.api.pagination import (
    CursorValue,
    Page,
    PageParams,
    decode_time_id_cursor,
    encode_cursor,
    get_page_params,
)
from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.rate_bucket import RateBucket
from autochannel.domain.errors import DomainError
from autochannel.jobs.ratelimit import current_day_used, current_tokens

router = APIRouter(tags=["fila"])

BACKEND_PREFIX: dict[str, str] = {"inline": "inline:", "agent": "agent:", "lambda": "lambda:"}
BackendName = Literal["inline", "agent", "lambda"]


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    type: str
    status: str
    priority: int
    attempts: int
    max_attempts: int
    rate_key: str | None
    required_capability: str
    backend: str | None
    progress: float | None
    progress_message: str | None
    # Produção a que o job pertence (vem do payload dos jobs de pipeline); None nos demais.
    production_id: str | None = None
    run_after: datetime
    error: dict[str, Any] | None
    created_at: datetime


class RateBucketOut(BaseModel):
    rate_key: str
    limits: dict[str, Any]
    tokens_available: float
    day_used: int
    day_limit: int | None
    penalty_until: datetime | None


def _backend_of(job: Job) -> str | None:
    """Derivado de `lease_owner` (`inline:…`, `agent:…`, `lambda:…`); sem coluna nova."""
    owner = job.worker_id or job.lease_owner or ""
    for name, prefix in BACKEND_PREFIX.items():
        if owner.startswith(prefix):
            return name
    return None


def _production_of(job: Job) -> str | None:
    value = (job.payload or {}).get("production_id")
    return str(value) if value else None


def _job_out(job: Job) -> JobOut:
    return JobOut(
        id=job.id,
        type=job.type,
        status=job.status,
        priority=job.priority,
        attempts=job.attempts,
        max_attempts=job.max_attempts,
        rate_key=job.rate_key,
        required_capability=job.required_capability,
        backend=_backend_of(job),
        progress=float(job.progress) if job.progress is not None else None,
        progress_message=job.progress_message,
        production_id=_production_of(job),
        run_after=job.run_after,
        error=job.error,
        created_at=job.created_at,
    )


class JobDetailOut(JobOut):
    """Um job com o resultado (ex.: candidatos de `assets.search`). Só existe no detalhe."""

    result: dict[str, Any] | None = None


@router.get("/jobs/{job_id}", response_model=JobDetailOut)
async def get_job(job_id: uuid.UUID, session: SessionDep) -> JobDetailOut:
    job = await session.get(Job, job_id)
    if job is None:
        raise DomainError(code="job.not_found", title="Job não encontrado", status=404)
    return JobDetailOut(**_job_out(job).model_dump(), result=job.result)


@router.get("/jobs", response_model=Page[JobOut])
async def list_jobs(
    session: SessionDep,
    page: Annotated[PageParams, Depends(get_page_params)],
    status: Annotated[str | None, Query(max_length=16)] = None,
    type: Annotated[str | None, Query(max_length=64)] = None,
    capability: Annotated[str | None, Query(max_length=16)] = None,
    backend: BackendName | None = None,
    project_id: uuid.UUID | None = None,
    production_id: uuid.UUID | None = None,
) -> Page[JobOut]:
    statement = select(Job)
    if status is not None:
        statement = statement.where(Job.status == status)
    if type is not None:
        statement = statement.where(Job.type == type)
    if capability is not None:
        statement = statement.where(Job.required_capability == capability)
    if backend is not None:
        prefix = BACKEND_PREFIX[backend]
        statement = statement.where(
            or_(Job.worker_id.startswith(prefix), Job.lease_owner.startswith(prefix))
        )
    if project_id is not None:
        statement = statement.where(Job.project_id == project_id)
    if production_id is not None:
        # O `payload` é a fonte (a coluna `production_id` não é preenchida pelos jobs de pipeline).
        statement = statement.where(Job.payload["production_id"].as_string() == str(production_id))
    if page.cursor is not None:
        last_created, last_id = decode_time_id_cursor(page.cursor)
        statement = statement.where(
            or_(
                Job.created_at < last_created,
                and_(Job.created_at == last_created, Job.id < last_id),
            )
        )
    statement = statement.order_by(Job.created_at.desc(), Job.id.desc()).limit(page.limit + 1)
    rows = list((await session.execute(statement)).scalars().all())

    has_more = len(rows) > page.limit
    items = rows[: page.limit]
    next_cursor = None
    if has_more and items:
        last = items[-1]
        values: list[CursorValue] = [last.created_at.isoformat(), str(last.id)]
        next_cursor = encode_cursor(values)
    return Page[JobOut](items=[_job_out(job) for job in items], next_cursor=next_cursor)


@router.get("/rate-buckets", response_model=list[RateBucketOut])
async def list_rate_buckets(session: SessionDep) -> list[RateBucketOut]:
    rows = (await session.execute(select(RateBucket).order_by(RateBucket.rate_key))).scalars()
    result: list[RateBucketOut] = []
    now = utcnow()
    for bucket in rows:
        limits = dict(bucket.limits or {})
        day_limit = limits.get("rpd")
        result.append(
            RateBucketOut(
                rate_key=bucket.rate_key,
                limits=limits,
                tokens_available=round(current_tokens(bucket, now), 4),
                day_used=current_day_used(bucket, now),
                day_limit=int(day_limit) if day_limit is not None else None,
                penalty_until=bucket.penalty_until,
            )
        )
    return result
