"""`POST /api/v1/agents/lease`: o agente pede trabalho por long-poll (F6-T01a, passo 4)."""

import asyncio
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import update

from autochannel.api.agents.deps import AgentDep
from autochannel.api.agents.router import require_hybrid
from autochannel.api.agents.segments import prepare_for_lease, worker_id_for
from autochannel.db.base import utcnow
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

    # Sem área de troca (perfil sem S3) não há como entregar segmento: o agente não reserva nada.
    transfer = request.app.state.transfer_store
    if transfer is None:
        return Response(status_code=204)

    factory = request.app.state.session_factory
    timeout = getattr(request.app.state, "lease_timeout_s", LEASE_TIMEOUT_S)
    worker_id = worker_id_for(agent.name)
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
            await session.commit()
        if job is not None:
            # O preparo roda fora da transação da reserva; `None` = o job já foi resolvido aqui
            # (cache ou falha), e o laço segue sem esperar.
            delivered = await prepare_for_lease(request, job, worker_id, transfer)
            if delivered is not None:
                return JSONResponse(delivered, status_code=200)
            continue
        remaining = deadline - loop.time()
        if remaining <= 0:
            return Response(status_code=204)
        await asyncio.sleep(min(POLL_INTERVAL_S, remaining))
