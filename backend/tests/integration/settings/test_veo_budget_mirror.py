"""Teto mensal do Veo espelhado em `budgets` (F3-T23, passo 2)."""

import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.budget import Budget
from autochannel.db.repositories import projects
from autochannel.settings.registry import Scope
from autochannel.settings.service import SettingsService


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "budget.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def _project(factory: async_sessionmaker[AsyncSession]) -> uuid.UUID:
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        await session.commit()
        return project.id


async def _veo_budget(
    factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID
) -> Budget | None:
    async with factory() as session:
        return await session.scalar(
            select(Budget).where(Budget.project_id == project_id, Budget.provider == "veo")
        )


async def test_saving_the_monthly_cap_creates_then_updates_the_veo_budget(
    engine: AsyncEngine,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _project(factory)

    async with factory() as session:
        await SettingsService(session).put_layer(
            Scope.PROJECT, project_id, "video_gen", {"veo": {"monthly_cap_usd": 5.0}}
        )
        await session.commit()
    created = await _veo_budget(factory, project_id)
    assert created is not None
    assert created.limit_usd == 5
    assert created.period == "monthly"
    assert created.on_exceed == "block_paid"
    assert created.alert_pct == 80

    async with factory() as session:
        await SettingsService(session).put_layer(
            Scope.PROJECT, project_id, "video_gen", {"veo": {"monthly_cap_usd": 7.5}}
        )
        await session.commit()
    updated = await _veo_budget(factory, project_id)
    assert updated is not None
    assert updated.id == created.id  # atualiza a mesma linha
    assert updated.limit_usd == 7.5
