"""`POST /api/v1/agents/lease`: o agente pede um job por long-poll (F6-T01a).

Autenticação própria (token de agente). O agente nunca recebe `io`: só `ffmpeg` e `gpu`, e só
os tipos de `AGENT_JOB_TYPES`. Cada tentativa usa uma sessão curta; nenhuma transação fica aberta
durante a espera.
"""

import asyncio
import uuid
from typing import Any

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import update

from autochannel.api.agents.deps import AgentDep, LeaseSettings, LeaseSettingsDep
from autochannel.api.agents.remote_io import build_remote_io
from autochannel.db.base import utcnow
from autochannel.db.models.render_agent import RenderAgent
from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.queue import complete, fail_job, reserve
from autochannel.jobs.registry import JobContext
from autochannel.jobs.types import Capability
from autochannel.pipeline.render_segments import prepare_segment, record_cached_segment

router = APIRouter(prefix="/agents")

AGENT_CAPABILITIES = frozenset({"ffmpeg", "gpu"})  # `io` é do servidor, nunca do agente
AGENT_JOB_TYPES = frozenset({"render.segment"})


class LeaseIn(BaseModel):
    capabilities: list[str] = Field(default_factory=list, max_length=8)
    slots_free: int = Field(ge=0, le=16)
    version: str | None = Field(default=None, max_length=32)
    os: str | None = Field(default=None, max_length=32)
    gpu: str | None = Field(default=None, max_length=128)


def effective_capabilities(requested: list[str], registered: list[str]) -> set[str]:
    """Interseção: o que o agente declara, o cadastro permite, e só `ffmpeg`/`gpu`."""
    return {cap for cap in requested if cap in AGENT_CAPABILITIES and cap in registered}


async def _touch_agent(request: Request, agent_id: Any, body: LeaseIn) -> None:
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
            .execution_options(synchronize_session=False)
        )
        await session.commit()


@router.post(
    "/lease",
    response_model=None,
    responses={200: {"description": "Job reservado"}, 204: {"description": "Nada"}},
)
async def lease_job(
    body: LeaseIn,
    request: Request,
    agent: AgentDep,
    settings: LeaseSettingsDep,
) -> Response | dict[str, Any]:
    await _touch_agent(request, agent.id, body)
    capabilities = effective_capabilities(body.capabilities, list(agent.capabilities or []))
    if body.slots_free == 0 or not capabilities:
        return Response(status_code=204)

    factory = request.app.state.session_factory
    worker_id = f"agent:{agent.name}"
    loop = asyncio.get_running_loop()
    deadline = loop.time() + settings.wait_s
    while True:
        async with factory() as session:
            job = await reserve(
                session,
                worker_id,
                {Capability(cap) for cap in capabilities},
                now=utcnow(),
                lease_seconds=settings.lease_seconds,
                job_types=AGENT_JOB_TYPES,
            )
            if job is not None:
                leased = {
                    "job_id": job.id,
                    "type": job.type,
                    "payload": dict(job.payload),
                    "project_id": job.project_id,
                    "lease_expires_at": job.lease_expires_at,
                }
                await session.commit()
                out = await _leased_response(request, leased, worker_id, settings)
                if out is not None:
                    return out
                # Cache resolveu ou o plano falhou: o job já foi concluído/falhou; tenta de novo.
                continue
            await session.rollback()
        remaining = deadline - loop.time()
        if remaining <= 0:
            return Response(status_code=204)
        await asyncio.sleep(min(settings.poll_s, remaining))


async def _leased_response(
    request: Request, leased: dict[str, Any], worker_id: str, settings: LeaseSettings
) -> dict[str, Any] | None:
    """Monta o lease com insumos e URLs. `None` = o job foi resolvido aqui (cache ou erro)."""
    factory = request.app.state.session_factory
    job_id: uuid.UUID = leased["job_id"]
    ctx = JobContext(
        job_id=job_id,
        job_type=leased["type"],
        worker_id=worker_id,
        session_factory=factory,
        project_id=leased["project_id"],
        storage_root=request.app.state.storage_root,
    )
    try:
        plan = await prepare_segment(ctx, leased["payload"])
    except PermanentError as exc:
        async with factory() as session:
            await fail_job(session, job_id, worker_id, exc, now=utcnow())
            await session.commit()
        return None
    if plan.cached_asset_id is not None:
        await record_cached_segment(ctx, plan)
        async with factory() as session:
            await complete(
                session,
                job_id,
                worker_id,
                {"segment_hash": plan.digest, "cached": True},
                now=utcnow(),
            )
            await session.commit()
        return None
    transfer = request.app.state.transfer_store
    if transfer is None:
        raise DomainError(code="agents.disabled", title="Agentes indisponíveis", status=404)
    io = await build_remote_io(transfer, plan, job_id)
    expires = leased["lease_expires_at"]
    return {
        "job_id": str(job_id),
        "type": leased["type"],
        "lease_expires_at": expires.isoformat() if expires else None,
        "heartbeat_every_s": settings.heartbeat_every_s,
        "args": io.args,
        "inputs": io.inputs,
        "output": io.output,
        "expect": io.expect,
    }
