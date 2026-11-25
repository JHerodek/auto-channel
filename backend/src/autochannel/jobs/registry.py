"""Registro de handlers por tipo de job e o contexto que o handler recebe."""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.api.events import EventBus
from autochannel.db.base import utcnow
from autochannel.db.models.project import Project
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.queue import update_progress
from autochannel.secrets.kek import KekProvider
from autochannel.usage.budget import EXCEEDED, check_budget


class JobHandler(Protocol):
    def __call__(
        self, ctx: "JobContext", payload: dict[str, Any]
    ) -> Awaitable[dict[str, Any] | None]: ...


HANDLERS: dict[str, JobHandler] = {}


def job_handler[F: JobHandler](job_type: str) -> Callable[[F], F]:
    """Decorador que registra um handler. Dois handlers para o mesmo tipo são erro.

    Devolve a função com o tipo original (e não `JobHandler`), para o retorno de cada handler
    continuar tipado onde ele é chamado direto (testes).
    """

    def decorator(fn: F) -> F:
        if job_type in HANDLERS:
            raise ValueError(f"handler já registrado para o tipo {job_type!r}")
        HANDLERS[job_type] = fn
        return fn

    return decorator


def get_handler(job_type: str) -> JobHandler | None:
    return HANDLERS.get(job_type)


def today_in(timezone: str, now: datetime | None = None) -> date:
    """Dia de hoje no fuso do projeto: o mês do orçamento vira à meia-noite do canal."""
    moment = now or utcnow()
    try:
        return moment.astimezone(ZoneInfo(timezone)).date()
    except (ZoneInfoNotFoundError, ValueError):
        return moment.date()


@dataclass
class JobContext:
    job_id: uuid.UUID
    job_type: str
    worker_id: str
    session_factory: async_sessionmaker[AsyncSession]
    project_id: uuid.UUID | None = None
    event_bus: EventBus | None = None
    kek: KekProvider | None = None  # cofre de credenciais (handlers que chamam provedores)
    allow_fake: bool = False  # provedor `fake` só no perfil dev
    storage_root: Path | None = None  # raiz dos arquivos de mídia (jobs de render e assets)

    async def require_budget(self, provider: str, estimated_cost_usd: Decimal) -> None:
        """Freio antes de chamada paga (F0-T20): teto estourado levanta `PermanentError`."""
        if self.project_id is None:
            return
        async with self.session_factory() as session:
            project = await session.get(Project, self.project_id)
            decision = await check_budget(
                session,
                self.project_id,
                provider,
                estimated_cost_usd,
                today=today_in(project.timezone if project is not None else "UTC"),
            )
        if not decision.allowed:
            raise PermanentError(
                decision.reason or EXCEEDED, f"teto de {provider} estourado ou ausente"
            )

    async def progress(self, value: float, message: str | None = None) -> None:
        """Reporta progresso (0 a 1). Sessão curta por chamada."""
        async with self.session_factory() as session:
            job = await update_progress(session, self.job_id, self.worker_id, value, message)
            await session.commit()
        if self.event_bus is not None:
            self.event_bus.publish(
                "job.updated",
                {
                    "job_id": str(self.job_id),
                    "type": self.job_type,
                    "status": job.status,
                    "progress": float(job.progress or 0),
                    "project_id": str(self.project_id) if self.project_id else None,
                },
                project_id=self.project_id,
            )
