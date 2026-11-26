"""Rota atual do render por segmento (F6-T03b). Lê o banco e decide, sem despachar nada.

Regras: agente online tem prioridade (T01a: segmento é dele). Sem agente, vale a ordem de
`RENDER_BACKENDS` com as vagas e a cota de GB-s do momento. O worker inline só pega
`render.segment` só quando a rota é `inline`; outra rota (ou nenhuma) deixa o segmento na fila.
"""

from datetime import date
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.agent.presence import AGENT_SEGMENT_TYPES, agent_status
from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.render_agent import RenderAgent
from autochannel.domain.errors import DomainError
from autochannel.jobs.types import JobStatus
from autochannel.render.backends.gbs import lambda_allowed
from autochannel.render.backends.select import KNOWN_BACKENDS, BackendState, choose_backend
from autochannel.settings.schemas import RenderSettings
from autochannel.settings.service import SettingsService
from autochannel.usage.service import spent_quantity

INLINE_SEGMENT_LIMIT: Final = 2  # mesma concorrência padrão do worker inline
LAMBDA_WORKER_ID: Final = "lambda:main"
LAMBDA_PROVIDER: Final = "lambda"
LAMBDA_METRIC: Final = "lambda_gb_s"
SEGMENT_TYPE: Final = "render.segment"


def default_render_backends(profile: str, *, lambda_ready: bool) -> str:
    """Ordem padrão quando `RENDER_BACKENDS` não é definido (F6-T05).

    No `hybrid`: agente do PC, depois Lambda (só se já configurado) e o inline do servidor. Sem a
    configuração do Lambda (antes do `apply` da F6-T04b) o painel sobe mesmo assim, sem ele.
    Fora do `hybrid` a ordem é só `inline` (o desktop não tem Lambda).
    """
    if profile != "hybrid":
        return "inline"
    return "agent,lambda,inline" if lambda_ready else "agent,inline"


def parse_order(raw: str, profile: str) -> list[str]:
    """`RENDER_BACKENDS` em lista. Backend desconhecido, ou `lambda` fora do hybrid, é erro."""
    order = [item.strip() for item in raw.split(",") if item.strip()]
    if not order:
        raise DomainError(code="render.backends_empty", title="RENDER_BACKENDS vazio", status=500)
    unknown = [name for name in order if name not in KNOWN_BACKENDS]
    if unknown:
        raise DomainError(
            code="render.backend_unknown",
            title="RENDER_BACKENDS tem um backend desconhecido",
            status=500,
            detail=", ".join(unknown),
        )
    if "lambda" in order and profile != "hybrid":
        raise DomainError(
            code="render.lambda_needs_hybrid",
            title="O backend lambda só existe no perfil hybrid",
            status=500,
        )
    return order


async def current_route(
    session_factory: async_sessionmaker[AsyncSession], order: list[str]
) -> str | None:
    """`agent`, `lambda`, `inline` ou `None` (nenhum disponível agora)."""
    async with session_factory() as session:
        agents = (await session.execute(select(RenderAgent.status, RenderAgent.last_seen_at))).all()
        if any(
            agent_status(status=st, last_seen_at=seen, now=utcnow()) == "online"
            for st, seen in agents
        ):
            await session.commit()
            return "agent"
        states = await _states(session, order)
        await session.commit()
    return choose_backend(order, states)


async def _states(session: AsyncSession, order: list[str]) -> dict[str, BackendState]:
    today: date = utcnow().date()
    values = (await SettingsService(session).resolve_for("render")).values
    render = RenderSettings.model_validate(values)
    lambda_in_flight = await count_leased_segments(session, LAMBDA_WORKER_ID)
    inline_in_flight = await _leased_prefix(session, "inline:")
    lambda_spent = await spent_quantity(session, LAMBDA_PROVIDER, LAMBDA_METRIC, today)
    states: dict[str, BackendState] = {
        "inline": BackendState("inline", True, inline_in_flight, INLINE_SEGMENT_LIMIT),
    }
    if "lambda" in order:
        under_cap = lambda_allowed(float(lambda_spent), 0.0, render.lambda_monthly_gb_s)
        states["lambda"] = BackendState(
            "lambda", under_cap, lambda_in_flight, render.lambda_max_concurrency
        )
    return states


async def count_leased_segments(session: AsyncSession, worker_id: str) -> int:
    count = await session.scalar(
        select(func.count())
        .select_from(Job)
        .where(
            Job.type == SEGMENT_TYPE,
            Job.status == JobStatus.LEASED.value,
            Job.lease_owner == worker_id,
        )
    )
    return int(count or 0)


async def _leased_prefix(session: AsyncSession, prefix: str) -> int:
    count = await session.scalar(
        select(func.count())
        .select_from(Job)
        .where(
            Job.type == SEGMENT_TYPE,
            Job.status == JobStatus.LEASED.value,
            Job.lease_owner.startswith(prefix),
        )
    )
    return int(count or 0)


def excluded_for_route(route: str | None) -> frozenset[str]:
    """Tipos que o worker inline deixa na fila: tudo que não é da rota `inline`."""
    if route == "inline":
        return frozenset()
    return AGENT_SEGMENT_TYPES
