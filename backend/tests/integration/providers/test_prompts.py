import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.prompt_template import PromptTemplate
from autochannel.db.repositories import projects
from autochannel.providers.llm.prompts.loader import SEEDS_DIR, load_seed_files, seed_prompts
from autochannel.providers.llm.prompts.resolver import get_active_template


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "prompts.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def _count(session: AsyncSession) -> int:
    return int(await session.scalar(select(func.count()).select_from(PromptTemplate)) or 0)


async def test_seeding_twice_does_not_duplicate(engine: AsyncEngine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        first = await seed_prompts(session)
        await session.commit()
    async with factory() as session:
        second = await seed_prompts(session)
        await session.commit()
        total = await _count(session)
    assert first == len(load_seed_files())
    assert second == 0
    assert total == len(load_seed_files())
    expected = len(load_seed_files(SEEDS_DIR))  # conta os seeds em disco, não um número fixo
    assert first == expected
    assert second == 0
    assert total == expected


async def test_project_override_wins_over_global(engine: AsyncEngine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        await seed_prompts(session)
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        session.add(
            PromptTemplate(
                scope_type="project",
                scope_id=project.id,
                kind="ideation",
                name="default",
                version=2,
                system_prompt="do projeto",
                user_template="x",
                output_schema={},
                variables=[],
                is_active=True,
            )
        )
        await session.commit()
        project_id = project.id

    async with factory() as session:
        resolved = await get_active_template(session, "ideation", project_id)
        fallback = await get_active_template(session, "ideation", uuid.uuid4())
    assert resolved.system_prompt == "do projeto"
    assert fallback.scope_type == "global"
