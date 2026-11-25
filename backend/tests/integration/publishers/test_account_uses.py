"""Instante de uso da cota por conta: `quota_consumed_at`, `updated_at` só de reserva (F5-T22)."""

import uuid
from datetime import timedelta
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.integration.pipeline.test_distribution_state import _add_publication
from tests.integration.pipeline.test_publish import NOW, _seed
from tests.integration.pipeline.test_render_segments_job import engine  # noqa: F401

from autochannel.db.models.publication import Publication
from autochannel.publishers import quota

OTHER = uuid.uuid4()  # a publicação de referência, que nunca existe


async def _set(
    factory: async_sessionmaker[AsyncSession], publication_id: uuid.UUID, **values: object
) -> None:
    async with factory() as session:
        row = await session.get(Publication, publication_id)
        assert row is not None
        for key, value in values.items():
            setattr(row, key, value)
        await session.commit()


async def _account_of(
    factory: async_sessionmaker[AsyncSession], publication_id: uuid.UUID
) -> uuid.UUID:
    async with factory() as session:
        row = await session.get(Publication, publication_id)
        assert row is not None
        return row.social_account_id


async def test_window_uses_the_consumption_instant_not_the_last_update(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _seed(factory, tmp_path, status="PUBLISHING", audited=True)
    publication = await _add_publication(
        factory, project_id, production_id, platform="instagram", status="uploaded"
    )
    consumed = NOW - timedelta(hours=20)
    # Outros fluxos reescrevem `updated_at` (comentários, calendário): não pode rejuvenescer o uso.
    await _set(factory, publication, quota_consumed_at=consumed, updated_at=NOW)
    account_id = await _account_of(factory, publication)

    async with factory() as session:
        uses = await quota.account_uses(session, account_id, OTHER)

    assert [value.replace(tzinfo=None) for value in uses] == [consumed.replace(tzinfo=None)]


async def test_rows_from_before_the_column_fall_back_to_updated_at(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _seed(factory, tmp_path, status="PUBLISHING", audited=True)
    publication = await _add_publication(
        factory, project_id, production_id, platform="instagram", status="uploaded"
    )
    stamp = NOW - timedelta(hours=3)
    await _set(factory, publication, quota_consumed_at=None, updated_at=stamp)
    account_id = await _account_of(factory, publication)

    async with factory() as session:
        uses = await quota.account_uses(session, account_id, OTHER)

    assert [value.replace(tzinfo=None) for value in uses] == [stamp.replace(tzinfo=None)]
