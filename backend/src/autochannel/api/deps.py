"""Dependências da API: sessão do banco e contexto de projeto (isolamento por `project_id`)."""

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.repositories import projects
from autochannel.domain.errors import DomainError


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Uma sessão por requisição; commit ao final, rollback se a rota levantar erro."""
    factory = request.app.state.session_factory
    async with factory() as session:
        yield session
        await session.commit()


SessionDep = Annotated[AsyncSession, Depends(get_session)]


@dataclass(frozen=True)
class ProjectContext:
    project_id: uuid.UUID
    slug: str
    timezone: str = "America/Sao_Paulo"


async def get_project_context(project_id: uuid.UUID, session: SessionDep) -> ProjectContext:
    project = await projects.get(session, project_id)
    if project is None:
        raise DomainError(code="project.not_found", title="Projeto não encontrado", status=404)
    return ProjectContext(project_id=project.id, slug=project.slug, timezone=project.timezone)


ProjectContextDep = Annotated[ProjectContext, Depends(get_project_context)]
