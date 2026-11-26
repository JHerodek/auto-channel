"""Rotas do usuário para gerir agentes (sessão e token da instância; só no `hybrid`)."""

import base64
import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from autochannel.agent.auth import new_agent_token, new_signing_key, seal_signing_key
from autochannel.agent.presence import REVOKED, agent_status
from autochannel.api.deps import SessionDep
from autochannel.db.base import utcnow
from autochannel.db.models.render_agent import RenderAgent
from autochannel.domain.errors import DomainError

router = APIRouter(prefix="/agents")


class AgentCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9 _.-]*$")
    capabilities: list[Literal["ffmpeg", "gpu"]] = Field(default=["ffmpeg"])
    slots: int = Field(default=1, ge=1, le=8)


class AgentCreatedOut(BaseModel):
    id: uuid.UUID
    name: str
    token: str  # mostrado UMA vez; nunca mais é devolvido
    signing_key: str  # base64; também mostrada UMA vez


class AgentOut(BaseModel):
    id: uuid.UUID
    name: str
    capabilities: list[str]
    slots: int
    version: str | None
    os: str | None
    gpu: str | None
    last_seen_at: datetime | None
    status: str


def _to_out(agent: RenderAgent, now: datetime) -> AgentOut:
    return AgentOut(
        id=agent.id,
        name=agent.name,
        capabilities=list(agent.capabilities or []),
        slots=agent.slots,
        version=agent.version,
        os=agent.os_name,
        gpu=agent.gpu,
        last_seen_at=agent.last_seen_at,
        status=agent_status(agent.status, agent.last_seen_at, now),
    )


@router.post("", status_code=status.HTTP_201_CREATED, response_model=AgentCreatedOut)
async def create_agent(
    body: AgentCreateIn, request: Request, session: SessionDep
) -> AgentCreatedOut:
    existing = await session.execute(select(RenderAgent.id).where(RenderAgent.name == body.name))
    if existing.first() is not None:
        raise DomainError(
            code="agents.name_taken", title="Já existe agente com este nome", status=409
        )
    token, token_hash = new_agent_token()
    signing_key = new_signing_key()
    agent_id = uuid.uuid4()
    enc, dek = seal_signing_key(agent_id, signing_key, request.app.state.kek.get(1))
    agent = RenderAgent(
        id=agent_id,
        name=body.name,
        token_hash=token_hash,
        capabilities=sorted(set(body.capabilities)),
        slots=body.slots,
        status="offline",
        signing_key_enc=enc,
        signing_key_dek=dek,
    )
    session.add(agent)
    await session.flush()
    # Token e chave aparecem só nesta resposta; nunca em GET, log ou banco em texto.
    return AgentCreatedOut(
        id=agent.id,
        name=agent.name,
        token=token,
        signing_key=base64.b64encode(signing_key).decode(),
    )


@router.get("", response_model=list[AgentOut])
async def list_agents(session: SessionDep) -> list[AgentOut]:
    rows = (await session.execute(select(RenderAgent).order_by(RenderAgent.name))).scalars()
    now = utcnow()
    return [_to_out(agent, now) for agent in rows]


@router.post("/{agent_id}/actions/revoke", response_model=AgentOut)
async def revoke_agent(agent_id: uuid.UUID, session: SessionDep) -> AgentOut:
    agent = await session.get(RenderAgent, agent_id)
    if agent is None:
        raise DomainError(code="agents.not_found", title="Agente não encontrado", status=404)
    agent.status = REVOKED
    await session.flush()
    return _to_out(agent, utcnow())
