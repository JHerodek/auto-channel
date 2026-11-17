from collections.abc import Callable

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.models import Project, User

SessionFactory = Callable[[], AsyncSession]


@pytest.fixture
async def session_factory(engine: AsyncEngine) -> SessionFactory:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def _add_and_commit(factory: SessionFactory, obj: User | Project) -> None:
    async with factory() as session:
        session.add(obj)
        await session.commit()


async def test_second_user_violates_singleton(session_factory: SessionFactory) -> None:
    await _add_and_commit(session_factory, User(name="Primeiro"))

    with pytest.raises(IntegrityError):
        await _add_and_commit(session_factory, User(name="Segundo"))


async def test_duplicate_project_slug_violates_unique(session_factory: SessionFactory) -> None:
    await _add_and_commit(session_factory, Project(name="Canal A", slug="canal-a"))

    with pytest.raises(IntegrityError):
        await _add_and_commit(session_factory, Project(name="Canal B", slug="canal-a"))
