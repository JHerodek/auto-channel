"""Acesso a `projects`. Só SQLAlchemy; regras de negócio ficam em `domain/`."""

import uuid
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.api.pagination import CursorValue, decode_time_id_cursor, encode_cursor
from autochannel.db.models.project import Project
from autochannel.domain.errors import DomainError
from autochannel.domain.project import ProjectStatus


async def create(session: AsyncSession, values: dict[str, Any]) -> Project:
    project = Project(**values)
    try:
        async with session.begin_nested():
            session.add(project)
            await session.flush()
    except IntegrityError as exc:
        raise DomainError(
            code="project.slug_taken",
            title="Slug já existe",
            status=409,
        ) from exc
    return project


async def get(session: AsyncSession, project_id: uuid.UUID) -> Project | None:
    return await session.get(Project, project_id)


async def get_by_slug(session: AsyncSession, slug: str) -> Project | None:
    result = await session.execute(select(Project).where(Project.slug == slug))
    return result.scalar_one_or_none()


async def list_page(
    session: AsyncSession,
    limit: int,
    cursor: str | None,
    status: ProjectStatus | None = None,
) -> tuple[list[Project], str | None]:
    """Página ordenada por `(created_at, id)`; o cursor guarda o último par visto."""
    statement = select(Project)
    if status is not None:
        statement = statement.where(Project.status == status)
    if cursor is not None:
        last_created, last_id = decode_time_id_cursor(cursor)
        statement = statement.where(
            or_(
                Project.created_at > last_created,
                and_(Project.created_at == last_created, Project.id > last_id),
            )
        )
    statement = statement.order_by(Project.created_at, Project.id).limit(limit + 1)
    rows = list((await session.execute(statement)).scalars().all())

    has_more = len(rows) > limit
    items = rows[:limit]
    next_cursor = None
    if has_more and items:
        last = items[-1]
        values: list[CursorValue] = [last.created_at.isoformat(), str(last.id)]
        next_cursor = encode_cursor(values)
    return items, next_cursor


async def update(session: AsyncSession, project: Project, values: dict[str, Any]) -> Project:
    for field, value in values.items():
        setattr(project, field, value)
    try:
        async with session.begin_nested():
            await session.flush()
    except IntegrityError as exc:
        raise DomainError(
            code="project.slug_taken",
            title="Slug já existe",
            status=409,
        ) from exc
    return project


async def delete(session: AsyncSession, project: Project) -> None:
    await session.delete(project)
    await session.flush()
