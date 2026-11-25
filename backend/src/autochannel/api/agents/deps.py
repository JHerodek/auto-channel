"""Autenticação das rotas de máquina do agente: `Authorization: Bearer acag_…` (F6-T01a).

Usa sessões curtas da fábrica, não a sessão da requisição: o long-poll do lease dura até 25 s, e
uma transação aberta segura o lock de escrita do SQLite (BEGIN IMMEDIATE, db/engine.py).
"""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select

from autochannel.agent.auth import AGENT_TOKEN_PREFIX, hash_agent_token, token_matches
from autochannel.db.models.render_agent import RenderAgent
from autochannel.domain.errors import DomainError


def _bearer_token(request: Request) -> str | None:
    authorization = request.headers.get("authorization", "")
    if not authorization.startswith("Bearer "):
        return None
    token = authorization[len("Bearer ") :]
    return token if token.startswith(AGENT_TOKEN_PREFIX) else None


async def get_agent(request: Request) -> RenderAgent:
    token = _bearer_token(request)
    if token is None:
        raise DomainError(code="agent.invalid_token", title="Token de agente inválido", status=401)
    factory = request.app.state.session_factory
    async with factory() as session:
        agent: RenderAgent | None = (
            await session.execute(
                select(RenderAgent).where(RenderAgent.token_hash == hash_agent_token(token))
            )
        ).scalar_one_or_none()
        await session.commit()
    if agent is None or not token_matches(token, agent.token_hash):
        raise DomainError(code="agent.invalid_token", title="Token de agente inválido", status=401)
    if agent.status == "revoked":
        raise DomainError(code="agent.revoked", title="Agente revogado", status=401)
    return agent


AgentDep = Annotated[RenderAgent, Depends(get_agent)]
