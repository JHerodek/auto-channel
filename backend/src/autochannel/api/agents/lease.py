"""`POST /api/v1/agents/lease`: o agente pede trabalho por long-poll (F6-T01a, passo 4)."""

import asyncio
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import update

from autochannel.agent.presence import ONLINE_HEARTBEAT_EVERY_S
from autochannel.api.agents.deps import AgentDep
from autochannel.api.agents.router import require_hybrid
from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.render_agent import RenderAgent
from autochannel.jobs.queue import reserve
from autochannel.jobs.types import Capability

router = APIRouter(prefix="/agents", tags=["agents"], dependencies=[Depends(require_hybrid)])

LEASE_TIMEOUT_S = 25.0  # tempo máximo do long-poll antes de responder 204
POLL_INTERVAL_S = 1.0
LEASE_SECONDS = 60
SEGMENT_TYPES = frozenset({"render.segment"})  # o agente só faz segmentos (ARQUITETURA §4.5)
AGENT_CAPABILITIES = frozenset({Capability.FFMPEG, Capability.GPU})  # nunca `io`


class LeaseIn(BaseModel):
    capabilities: list[str] = Field(default_factory=list, max_length=8)
    slots_free: int = Field(ge=0, le=8)
    version: str | None = Field(default=None, max_length=32)
    os: str | None = Field(default=None, max_length=16)
    gpu: str | None = Field(default=None, max_length=64)


def effective_capabilities(registered: list[Any], offered: list[str]) -> set[Capability]:
    """Interseção do cadastrado com o oferecido, limitada a `ffmpeg` e `gpu`."""
    allowed = {Capability(value) for value in registered if value in {"ffmpeg", "gpu"}}
    return {cap for cap in AGENT_CAPABILITIES if cap in allowed and cap.value in offered}


def _lease_payload(job: Job) -> dict[str, Any]:
    return {
        "job_id": str(job.id),
        "type": job.type,
        "payload": job.payload,
        "lease_expires_at": job.lease_expires_at.isoformat() if job.lease_expires_at else None,
        "heartbeat_every_s": ONLINE_HEARTBEAT_EVERY_S,
    }


async def _touch(request: Request, agent_id: uuid.UUID, body: LeaseIn) -> None:
    factory = request.app.state.session_factory
    async with factory() as session:
        await session.execute(
            update(RenderAgent)
            .where(RenderAgent.id == agent_id)
            .values(
                last_seen_at=utcnow(),
                version=body.version,
                os=body.os,
                gpu=body.gpu,
                status="online",
            )
        )
        await session.commit()


@router.post("/lease", response_model=None, responses={204: {"description": "Sem trabalho"}})
async def lease(request: Request, body: LeaseIn, agent: AgentDep) -> Response:
    await _touch(request, agent.id, body)
    capabilities = effective_capabilities(agent.capabilities, body.capabilities)
    if body.slots_free == 0 or not capabilities:
        return Response(status_code=204)

    factory = request.app.state.session_factory
    timeout = getattr(request.app.state, "lease_timeout_s", LEASE_TIMEOUT_S)
    worker_id = f"agent:{agent.name}"
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        async with factory() as session:
            job = await reserve(
                session,
                worker_id,
                capabilities,
                now=utcnow(),
                lease_seconds=LEASE_SECONDS,
                job_types=SEGMENT_TYPES,
            )
            if job is not None:
                payload = _lease_payload(job)
                await session.commit()
                return JSONResponse(payload, status_code=200)
            await session.commit()
        remaining = deadline - loop.time()
        if remaining <= 0:
            return Response(status_code=204)
        await asyncio.sleep(min(POLL_INTERVAL_S, remaining))
