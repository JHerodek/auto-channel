"""Dependências das rotas de agente: perfil `hybrid` e autenticação por token de agente."""

import hmac
from dataclasses import dataclass
from typing import Annotated, Final

from fastapi import Depends, Request
from sqlalchemy import select

from autochannel.agent.auth import TOKEN_PREFIX, hash_token
from autochannel.db.models.render_agent import RenderAgent
from autochannel.domain.errors import DomainError

REVOKED: Final = "revoked"


def require_hybrid(request: Request) -> None:
    """Fora do perfil `hybrid` as rotas de agente não existem (404)."""
    if request.app.state.deploy_profile != "hybrid":
        raise DomainError(code="agents.disabled", title="Agentes indisponíveis", status=404)


@dataclass(frozen=True)
class LeaseSettings:
    """Tempos do long-poll. Injetáveis pelos testes (`app.dependency_overrides`)."""

    wait_s: float = 25.0
    poll_s: float = 1.0
    heartbeat_every_s: int = 15
    lease_seconds: int = 60


def get_lease_settings() -> LeaseSettings:
    return LeaseSettings()


async def get_agent(request: Request) -> RenderAgent:
    """Lê `Authorization: Bearer acag_…`. Sessão curta própria: sem transação aberta na espera."""
    header = request.headers.get("authorization", "")
    if not header.startswith("Bearer ") or not header.removeprefix("Bearer ").startswith(
        TOKEN_PREFIX
    ):
        raise DomainError(code="agent.invalid_token", title="Token de agente inválido", status=401)
    digest = hash_token(header.removeprefix("Bearer ").strip())
    factory = request.app.state.session_factory
    async with factory() as session:
        agent: RenderAgent | None = (
            await session.execute(select(RenderAgent).where(RenderAgent.token_hash == digest))
        ).scalar_one_or_none()
        if agent is None or not hmac.compare_digest(agent.token_hash, digest):
            raise DomainError(
                code="agent.invalid_token", title="Token de agente inválido", status=401
            )
        if agent.status == REVOKED:
            raise DomainError(code="agent.revoked", title="Agente revogado", status=401)
        return agent


AgentDep = Annotated[RenderAgent, Depends(get_agent)]
LeaseSettingsDep = Annotated[LeaseSettings, Depends(get_lease_settings)]
