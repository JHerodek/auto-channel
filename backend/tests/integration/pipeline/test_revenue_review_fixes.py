"""Correções da validação da Fase 4 no backend de receita (banco real, sem rede)."""

# ruff: noqa: F811  (o fixture `engine` é reimportado de propósito)

import asyncio
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.integration.pipeline.test_render_segments_job import engine  # noqa: F401
from tests.integration.pipeline.test_revenue_collect import (
    _ctx,
    _days,
    _seed,
    fake_google,  # noqa: F401
    fixed_clock,  # noqa: F401
)
from tests.integration.pipeline.test_revenue_upsert import _count, _entry, _project

from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.monetization_link import MonetizationLink
from autochannel.db.models.project import Project
from autochannel.db.models.revenue_entry import RevenueEntry
from autochannel.db.models.usage_record import UsageRecord
from autochannel.pipeline import compliance as compliance_pipeline
from autochannel.pipeline import revenue, revenue_metrics
from autochannel.pipeline import revenue_read as read
from autochannel.pipeline.revenue import upsert_entry
from autochannel.publishers.youtube import revenue as yt

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


async def test_values_with_more_than_four_places_are_idempotent(engine: AsyncEngine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _project(factory)
    results = []
    for _ in range(2):
        async with factory() as session:
            results.append(await upsert_entry(session, _entry(project_id, "1.23456"), now=NOW))
            await session.commit()
    assert results == ["inserted", "unchanged"]


def test_api_values_are_quantized_to_four_places() -> None:
    payload = {
        "columnHeaders": [{"name": "day"}, {"name": "estimatedRevenue"}],
        "rows": [["2026-12-07", 0.123456789]],
    }
    assert yt.parse_daily(payload)[0].total == Decimal("0.1235")


async def test_concurrent_upserts_of_the_channel_row_do_not_duplicate(
    engine: AsyncEngine,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _project(factory)

    async def one() -> str:
        async with factory() as session:
            result = await upsert_entry(session, _entry(project_id, "3.00"), now=NOW)
            await session.commit()
            return result

    results = await asyncio.gather(*(one() for _ in range(8)))

    assert results.count("inserted") == 1
    assert await _count(factory, project_id) == 1


async def test_day_missing_from_the_api_window_is_zeroed(
    engine: AsyncEngine, fixed_clock: None, fake_google: dict[str, Any]
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _seed(factory)
    ctx = _ctx(factory, project_id)
    await revenue.collect_revenue(ctx, {"project_id": str(project_id)})

    # A API revisou 2026-12-08 para zero e omitiu o dia.
    fake_google["result"] = _days()[:1]
    result = await revenue.collect_revenue(ctx, {"project_id": str(project_id)})

    assert result["zeroed"] == 2  # ads e other; premium já era 0
    async with factory() as session:
        total = await session.scalar(
            select(func.sum(RevenueEntry.amount)).where(
                RevenueEntry.project_id == project_id,
                RevenueEntry.occurred_on == date(2026, 12, 8),
            )
        )
        assert total == Decimal("0")


async def test_negative_other_is_reported_in_the_job_result(
    engine: AsyncEngine, fixed_clock: None, fake_google: dict[str, Any]
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _seed(factory)
    fake_google["result"] = [
        yt.DailyRevenue(
            day=date(2026, 12, 7), total=Decimal("1.00"), ads=Decimal("1.10"), premium=Decimal("0")
        )
    ]
    result = await revenue.collect_revenue(
        _ctx(factory, project_id), {"project_id": str(project_id)}
    )
    assert result["negative_other_days"] == ["2026-12-07"]


async def test_many_small_daily_costs_are_not_lost_in_the_margin(engine: AsyncEngine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _project(factory)
    async with factory() as session:
        for day in range(1, 31):
            session.add(
                UsageRecord(
                    project_id=project_id,
                    provider="gemini",
                    metric="tokens",
                    quantity=Decimal(1),
                    cost_usd=Decimal("0.0030"),
                    occurred_on=date(2026, 11, day),
                )
            )
        await session.commit()
        costs = await read.period_costs(session, project_id, date(2026, 11, 1), date(2026, 11, 30))
    assert costs[date(2026, 11, 1)] == Decimal("0.0030")
    assert sum(costs.values()) == Decimal("0.0900")
    assert revenue_metrics.money(sum(costs.values(), Decimal(0))) == Decimal("0.09")


async def test_views_and_labels_are_filtered_by_project(engine: AsyncEngine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    from tests.integration.pipeline.test_analytics_collect import _seed as seed_publication

    project_id, publication_id = await seed_publication(factory, published_at=NOW)
    other = await _project(factory, "Outro")
    async with factory() as session:
        session.add(
            AnalyticsSnapshot(
                project_id=project_id,
                publication_id=publication_id,
                captured_at=NOW,
                window="d7",
                views=10,
            )
        )
        await session.commit()
        assert await read.views_by_publication(session, project_id, {publication_id}) == {
            publication_id: 10
        }
        assert await read.views_by_publication(session, other, {publication_id}) == {}
        assert await read.publication_labels(session, other, {publication_id}) == {}
        assert publication_id in await read.publication_labels(
            session, project_id, {publication_id}
        )


async def test_active_monetization_link_in_the_description_requires_disclosure(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _project(factory)
    async with factory() as session:
        session.add(
            MonetizationLink(
                project_id=project_id,
                name="Loja",
                url="https://minhaloja.example/produto",
                disclosure_text="Link de afiliado",
                is_active=True,
            )
        )
        await session.commit()
        seo = SimpleNamespace(
            description="Compre aqui: https://minhaloja.example/produto",
            extra={},
            title="t",
            tags=[],
            hashtags=[],
            synthetic_content=False,
            made_for_kids=False,
        )

        async def fake_seo(_session: AsyncSession, _production_id: uuid.UUID) -> Any:
            return seo

        monkeypatch.setattr(compliance_pipeline, "latest_seo", fake_seo)
        project = await session.get(Project, project_id)
        assert project is not None
        production = SimpleNamespace(
            id=uuid.uuid4(), project_id=project_id, current_script_id=None, created_at=NOW
        )
        facts = await compliance_pipeline.collect_facts(session, production, project)  # type: ignore[arg-type]

    assert facts.affiliate_link is True
    assert facts.affiliate_disclosed_first is False
