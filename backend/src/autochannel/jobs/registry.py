"""Registro de handlers por tipo de job e o contexto que o handler recebe."""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Protocol

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.db.base import utcnow
from autochannel.jobs.queue import update_progress


class JobHandler(Protocol):
    def __call__(
        self, ctx: "JobContext", payload: dict[str, Any]
    ) -> Awaitable[dict[str, Any] | None]: ...


HANDLERS: dict[str, JobHandler] = {}


def job_handler(job_type: str) -> Callable[[JobHandler], JobHandler]:
    """Decorador que registra um handler. Dois handlers para o mesmo tipo são erro."""

    def decorator(fn: JobHandler) -> JobHandler:
        if job_type in HANDLERS:
            raise ValueError(f"handler já registrado para o tipo {job_type!r}")
        HANDLERS[job_type] = fn
        return fn

    return decorator


def get_handler(job_type: str) -> JobHandler | None:
    return HANDLERS.get(job_type)


@dataclass
class JobContext:
    job_id: uuid.UUID
    worker_id: str
    session_factory: async_sessionmaker[AsyncSession]

    async def progress(self, value: float, message: str | None = None) -> None:
        """Reporta progresso (0 a 1). Sessão curta por chamada."""
        async with self.session_factory() as session:
            await update_progress(session, self.job_id, self.worker_id, value, message)
            await session.commit()


__all__ = ["HANDLERS", "JobContext", "JobHandler", "get_handler", "job_handler", "utcnow"]
