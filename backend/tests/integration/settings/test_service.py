import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.models.setting import Setting
from autochannel.domain.errors import DomainError
from autochannel.settings.registry import Scope
from autochannel.settings.service import SettingsService


@pytest.fixture
async def factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def test_put_global_twice_keeps_one_row_and_bumps_version(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        service = SettingsService(session)
        await service.put_layer(Scope.GLOBAL, None, "ai", {"temperature": 0.5})
        await service.put_layer(Scope.GLOBAL, None, "ai", {"temperature": 0.6})
        await session.commit()

    async with factory() as session:
        count = await session.scalar(select(func.count()).select_from(Setting))
        row = (await session.execute(select(Setting))).scalar_one()

    assert count == 1
    assert row.version == 2
    assert row.value == {"temperature": 0.6}


async def test_video_gen_in_production_is_rejected(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        with pytest.raises(DomainError) as info:
            await SettingsService(session).put_layer(
                Scope.PRODUCTION, uuid.uuid4(), "video_gen", {"enabled": True}
            )

    assert info.value.status == 422
    assert info.value.code == "setting.scope_not_allowed"


async def test_resolution_reads_layers_from_db(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    project = uuid.uuid4()
    async with factory() as session:
        service = SettingsService(session)
        await service.put_layer(Scope.GLOBAL, None, "ai", {"temperature": 0.5})
        await service.put_layer(Scope.PROJECT, project, "ai", {"model": "x"})
        await session.commit()

    async with factory() as session:
        resolved = await SettingsService(session).resolve_for("ai", project_id=project)

    assert resolved.values["temperature"] == 0.5
    assert resolved.origins["model"] == "project"


async def test_invalid_value_is_rejected(factory: async_sessionmaker[AsyncSession]) -> None:
    async with factory() as session:
        with pytest.raises(DomainError) as info:
            await SettingsService(session).put_layer(
                Scope.GLOBAL, None, "video", {"fps": "nao-e-numero"}
            )

    assert info.value.code == "setting.invalid_value"
