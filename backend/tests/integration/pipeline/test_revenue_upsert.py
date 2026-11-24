"""Upsert idempotente de receita (F4-T10) com banco real: a chave natural não duplica."""

# ruff: noqa: F811  (o fixture `engine` é reimportado de propósito)

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.integration.pipeline.test_analytics_collect import _seed as _seed_publication
from tests.integration.pipeline.test_render_segments_job import engine  # noqa: F401

from autochannel.db.models.project import Project
from autochannel.db.models.revenue_entry import RevenueEntry
from autochannel.pipeline.revenue import RevenueEntryIn, upsert_entry

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
DAY = date(2026, 12, 7)


async def _project(factory: async_sessionmaker[AsyncSession], name: str = "Canal") -> uuid.UUID:
    async with factory() as session:
        project = Project(
            id=uuid.uuid4(),
            name=name,
            slug=f"canal-{uuid.uuid4().hex[:6]}",
            language="pt-BR",
            timezone="America/Sao_Paulo",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(project)
        await session.commit()
        return project.id


def _entry(project_id: uuid.UUID, amount: str, **overrides: object) -> RevenueEntryIn:
    fields: dict[str, object] = {
        "project_id": project_id,
        "source": "youtube_api",
        "stream": "ads",
        "occurred_on": DAY,
        "amount": Decimal(amount),
        "currency": "USD",
        "amount_usd": Decimal(amount),
        "is_estimated": True,
    }
    fields.update(overrides)
    return RevenueEntryIn(**fields)  # type: ignore[arg-type]


async def _count(factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID) -> int:
    async with factory() as session:
        return int(
            await session.scalar(
                select(func.count())
                .select_from(RevenueEntry)
                .where(RevenueEntry.project_id == project_id)
            )
            or 0
        )


async def test_same_row_twice_is_inserted_then_unchanged(engine: AsyncEngine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _project(factory)

    async with factory() as session:
        first = await upsert_entry(session, _entry(project_id, "12.30"), now=NOW)
        await session.commit()
    async with factory() as session:
        second = await upsert_entry(session, _entry(project_id, "12.30"), now=NOW)
        await session.commit()

    assert (first, second) == ("inserted", "unchanged")
    assert await _count(factory, project_id) == 1


async def test_revised_value_updates_the_row(engine: AsyncEngine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _project(factory)
    async with factory() as session:
        await upsert_entry(session, _entry(project_id, "12.30"), now=NOW)
        await session.commit()

    async with factory() as session:
        result = await upsert_entry(session, _entry(project_id, "12.95"), now=NOW)
        await session.commit()

    assert result == "updated"
    async with factory() as session:
        row = await session.scalar(
            select(RevenueEntry).where(RevenueEntry.project_id == project_id)
        )
        assert row is not None
        assert row.amount == Decimal("12.95")
        assert row.amount_usd == Decimal("12.95")


async def test_null_publication_respects_the_natural_key(
    engine: AsyncEngine,
) -> None:
    # Em SQLite a UNIQUE não protege publication_id nulo; quem protege é a consulta IS NULL.
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _project(factory)

    results = []
    for _ in range(2):
        async with factory() as session:
            results.append(await upsert_entry(session, _entry(project_id, "3.00"), now=NOW))
            await session.commit()

    assert results == ["inserted", "unchanged"]
    assert await _count(factory, project_id) == 1


async def test_publication_row_is_separate_from_channel_row(
    engine: AsyncEngine,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, publication_id = await _seed_publication(factory, published_at=NOW)
    async with factory() as session:
        await upsert_entry(session, _entry(project_id, "3.00"), now=NOW)
        await session.commit()

    async with factory() as session:
        result = await upsert_entry(
            session, _entry(project_id, "3.00", publication_id=None), now=NOW
        )
        video = await upsert_entry(
            session,
            _entry(project_id, "1.00", publication_id=publication_id),
            now=NOW,
        )
        await session.commit()

    assert result == "unchanged"
    assert video == "inserted"
    assert await _count(factory, project_id) == 2


async def test_same_key_in_two_projects_does_not_collide(
    engine: AsyncEngine,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    first_project = await _project(factory, "Um")
    second_project = await _project(factory, "Dois")

    async with factory() as session:
        a = await upsert_entry(session, _entry(first_project, "5.00"), now=NOW)
        b = await upsert_entry(session, _entry(second_project, "5.00"), now=NOW)
        await session.commit()

    assert (a, b) == ("inserted", "inserted")
    assert await _count(factory, first_project) == 1
    assert await _count(factory, second_project) == 1
