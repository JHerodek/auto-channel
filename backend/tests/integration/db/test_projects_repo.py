import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.models import project as _project_model  # noqa: F401
from autochannel.db.repositories import projects
from autochannel.domain.errors import DomainError

pytestmark = pytest.mark.asyncio


async def _prepare(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def test_create_list_and_paginate_projects(engine: AsyncEngine) -> None:
    factory = await _prepare(engine)
    async with factory() as session:
        for name in ["alpha", "beta", "gamma"]:
            await projects.create(session, {"name": name, "slug": f"slug-{name}"})
        await session.commit()

    async with factory() as session:
        first, cursor = await projects.list_page(session, limit=2, cursor=None)
        second, next_cursor = await projects.list_page(session, limit=2, cursor=cursor)

    # Empates de created_at (relógio do Windows) são desempatados pelo id: a ordem
    # entre os três não é fixa, mas as páginas não se repetem e cobrem tudo.
    assert len(first) == 2
    assert cursor is not None
    assert len(second) == 1
    assert next_cursor is None
    assert sorted(p.name for p in first + second) == ["alpha", "beta", "gamma"]


async def test_duplicate_slug_raises_slug_taken(engine: AsyncEngine) -> None:
    factory = await _prepare(engine)
    async with factory() as session:
        await projects.create(session, {"name": "a", "slug": "dup-slug"})
        await session.commit()

    async with factory() as session:
        with pytest.raises(DomainError) as info:
            await projects.create(session, {"name": "b", "slug": "dup-slug"})

    assert info.value.code == "project.slug_taken"
    assert info.value.status == 409
