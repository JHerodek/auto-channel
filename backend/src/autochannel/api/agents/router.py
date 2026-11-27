"""Gestão dos agentes pelo usuário (sessão + token da instância). Desligado fora do `hybrid`."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from autochannel.agent.auth import (
    new_agent_token,
    new_signing_key,
    seal_signing_key,
    signing_key_b64,
)
from autochannel.agent.presence import agent_status
from autochannel.api.deps import SessionDep
from autochannel.audit.service import audit_request
from autochannel.db.base import utcnow
from autochannel.db.models.render_agent import RenderAgent
from autochannel.domain.errors import DomainError

AGENT_CAPABILITIES = frozenset({"ffmpeg", "gpu"})  # o agente nunca recebe `io` (ARQUITETURA §4.5)


def require_hybrid(request: Request) -> None:
    """Fora do perfil `hybrid` a rota "não existe" (ARQUITETURA §6)."""
    if request.app.state.deploy_profile != "hybrid":
        raise DomainError(code="agents.disabled", title="Agentes indisponíveis", status=404)


router = APIRouter(prefix="/agents", tags=["agents"], dependencies=[Depends(require_hybrid)])


class AgentCreate(BaseModel):
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,62}$")
    capabilities: list[str] = Field(default_factory=lambda: ["ffmpeg"], max_length=4)
    slots: int = Field(default=1, ge=1, le=8)


class AgentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    capabilities: list[str]
    slots: int
    version: str | None
    os: str | None
    gpu: str | None
    last_seen_at: datetime | None
    status: str


class AgentCreated(BaseModel):
    id: uuid.UUID
    name: str
    token: str  # mostrado uma única vez
    signing_key: str  # base64, também uma única vez (F6-T01b)


@router.post("", status_code=201, response_model=AgentCreated)
async def create_agent(
    body: AgentCreate, request: Request, session: SessionDep, response: Response
) -> AgentCreated:
    unknown = set(body.capabilities) - AGENT_CAPABILITIES
    if unknown:
        raise DomainError(
            code="agent.invalid_capability",
            title="Capacidade não permitida ao agente",
            status=422,
            detail=", ".join(sorted(unknown)),
        )
    token, token_hash = new_agent_token()
    agent_id = uuid.uuid4()
    signing_key = new_signing_key()
    sealed = seal_signing_key(signing_key, agent_id, request.app.state.kek)
    agent = RenderAgent(
        id=agent_id,
        name=body.name,
        token_hash=token_hash,
        capabilities=sorted(set(body.capabilities)),
        slots=body.slots,
        status="offline",
        signing_key_enc=sealed.encrypted_payload,
        signing_key_dek=sealed.encrypted_dek,
    )
    session.add(agent)
    await session.flush()
    # Token e chave aparecem uma única vez: a resposta não pode ir para cache.
    response.headers["Cache-Control"] = "no-store"
    await audit_request(
        session,
        request,
        action="agent.create",
        entity="render_agent",
        entity_id=str(agent.id),
        after={"name": agent.name, "capabilities": agent.capabilities, "slots": agent.slots},
    )
    return AgentCreated(
        id=agent.id,
        name=agent.name,
        token=token,
        signing_key=signing_key_b64(signing_key),
    )


@router.get("", response_model=list[AgentOut])
async def list_agents(session: SessionDep) -> list[AgentOut]:
    result = await session.execute(select(RenderAgent).order_by(RenderAgent.name))
    now = utcnow()
    out: list[AgentOut] = []
    for agent in result.scalars().all():
        view = AgentOut.model_validate(agent)
        view.status = agent_status(status=agent.status, last_seen_at=agent.last_seen_at, now=now)
        out.append(view)
    return out


@router.post("/{agent_id}/actions/revoke", response_model=AgentOut)
async def revoke_agent(agent_id: uuid.UUID, request: Request, session: SessionDep) -> RenderAgent:
    agent = await session.get(RenderAgent, agent_id)
    if agent is None:
        raise DomainError(code="agent.not_found", title="Agente não encontrado", status=404)
    agent.status = "revoked"
    agent.updated_at = utcnow()
    await session.flush()
    await audit_request(
        session,
        request,
        action="agent.revoke",
        entity="render_agent",
        entity_id=str(agent.id),
    )
    return agent
