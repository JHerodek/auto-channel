"""Heartbeat do agente: `POST /api/v1/agents/jobs/{job_id}/heartbeat` (F6-T01a, passo 5).

Mantém o lease, reporta progresso e responde se o job foi cancelado.
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import update

from autochannel.api.agents.deps import AgentDep
from autochannel.api.agents.router import require_hybrid
from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.render_agent import RenderAgent
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import extend_lease, update_progress
from autochannel.jobs.types import JobStatus

router = APIRouter(prefix="/agents", tags=["agents"], dependencies=[Depends(require_hybrid)])

LEASE_SECONDS = 60


class HeartbeatIn(BaseModel):
    progress: float = Field(ge=0, le=1)
    message: str | None = Field(default=None, max_length=255)


class HeartbeatOut(BaseModel):
    cancel: bool


@router.post("/jobs/{job_id}/heartbeat", response_model=HeartbeatOut)
async def heartbeat(
    job_id: uuid.UUID, body: HeartbeatIn, request: Request, agent: AgentDep
) -> dict[str, Any]:
    worker_id = f"agent:{agent.name}"
    factory = request.app.state.session_factory
    now = utcnow()
    async with factory() as session:
        await session.execute(
            update(RenderAgent).where(RenderAgent.id == agent.id).values(last_seen_at=now)
        )
        job = await session.get(Job, job_id)
        cancelled = job is not None and job.status == JobStatus.CANCELLED.value
        if cancelled and job is not None and job.worker_id == worker_id:
            await session.commit()
            return {"cancel": True}
        if job is None or job.lease_owner != worker_id:
            await session.commit()
            raise DomainError(
                code="jobs.lease_lost",
                title="O job não está mais reservado por este agente",
                status=409,
            )
        await extend_lease(session, job_id, worker_id, now=now, lease_seconds=LEASE_SECONDS)
        await update_progress(session, job_id, worker_id, body.progress, body.message)
        await session.commit()
        payload = {
            "job_id": str(job.id),
            "type": job.type,
            "status": job.status,
            "progress": body.progress,
            "project_id": str(job.project_id) if job.project_id else None,
        }
    request.app.state.event_bus.publish("job.updated", payload, project_id=job.project_id)
    return {"cancel": False}
