"""`POST /api/v1/agents/jobs/{job_id}/heartbeat` (F6-T01a). Autenticação do agente, sem sessão."""

import uuid

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from autochannel.api.agents.deps import AgentDep, LeaseSettingsDep
from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.jobs.queue import extend_lease, update_progress
from autochannel.jobs.types import JobStatus

router = APIRouter(prefix="/agents")


class HeartbeatIn(BaseModel):
    progress: float = Field(ge=0.0, le=1.0)
    message: str | None = Field(default=None, max_length=200)


class HeartbeatOut(BaseModel):
    cancel: bool


@router.post("/jobs/{job_id}/heartbeat", response_model=HeartbeatOut)
async def heartbeat(
    job_id: uuid.UUID,
    body: HeartbeatIn,
    request: Request,
    agent: AgentDep,
    settings: LeaseSettingsDep,
) -> HeartbeatOut:
    worker_id = f"agent:{agent.name}"
    factory = request.app.state.session_factory
    async with factory() as session:
        job = await session.get(Job, job_id)
        if (
            job is not None
            and job.status == JobStatus.CANCELLED.value
            and job.worker_id == worker_id
        ):
            return HeartbeatOut(cancel=True)
        # Lease de outro agente ou job fora de `leased` vira 409 `jobs.lease_lost` (F0-T13a).
        await extend_lease(
            session, job_id, worker_id, now=utcnow(), lease_seconds=settings.lease_seconds
        )
        await update_progress(session, job_id, worker_id, body.progress, body.message)
        project_id = job.project_id if job is not None else None
        await session.commit()
    request.app.state.event_bus.publish(
        "job.updated",
        {"job_id": str(job_id), "progress": body.progress},
        project_id=project_id,
    )
    return HeartbeatOut(cancel=False)
