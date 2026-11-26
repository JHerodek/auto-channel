"""Coleta diária de receita (F4-T10) com banco real e Google simulado: sem rede, sem duplicar."""

# ruff: noqa: F811  (o fixture `engine` é reimportado de propósito)

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, cast

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.integration.pipeline.test_render_segments_job import engine  # noqa: F401

from autochannel.db.models.job import Job
from autochannel.db.models.project import Project
from autochannel.db.models.revenue_entry import RevenueEntry
from autochannel.db.models.social_account import SocialAccount
from autochannel.db.models.strategy_report import StrategyReport
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import revenue
from autochannel.publishers.youtube import revenue as yt
from autochannel.publishers.youtube.analytics import (
    YOUTUBE_ANALYTICS_RATE_KEY,
    youtube_analytics_rate_key,
)
from autochannel.publishers.youtube.auth import REVENUE_SCOPE

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


async def _seed(factory: async_sessionmaker[AsyncSession]) -> uuid.UUID:
    return (await _seed_with_account(factory))[0]


async def _seed_with_account(
    factory: async_sessionmaker[AsyncSession],
) -> tuple[uuid.UUID, uuid.UUID]:
    async with factory() as session:
        project = Project(
            id=uuid.uuid4(),
            name="Canal",
            slug=f"canal-{uuid.uuid4().hex[:6]}",
            language="pt-BR",
            timezone="America/Sao_Paulo",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(project)
        await session.flush()
        account_id = uuid.uuid4()
        session.add(
            SocialAccount(
                id=account_id,
                project_id=project.id,
                platform="youtube",
                external_account_id="UC-canal",
                status="connected",
                connected_at=NOW,
                scopes=[REVENUE_SCOPE],
                extra={},
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.commit()
        return project.id, account_id


def _days(ads_on_second: str = "0.90") -> list[yt.DailyRevenue]:
    """Dois dias fictícios; o segundo pode ser revisado para testar o `updated`."""
    return [
        yt.DailyRevenue(
            day=date(2026, 12, 7),
            total=Decimal("1.23"),
            ads=Decimal("1.10"),
            premium=Decimal("0.05"),
        ),
        yt.DailyRevenue(
            day=date(2026, 12, 8),
            total=Decimal("0.98"),
            ads=Decimal(ads_on_second),
            premium=Decimal("0.00"),
        ),
    ]


def _ctx(factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID) -> JobContext:
    return JobContext(
        uuid.uuid4(),
        revenue.COLLECT,
        "test",
        factory,
        project_id=project_id,
        kek=cast(Any, object()),  # o token é trocado pelo teste; o cofre não é usado
    )


@pytest.fixture
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(revenue, "utcnow", lambda: NOW)


@pytest.fixture
def fake_google(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Google simulado: `state["result"]` define a resposta da próxima consulta."""
    state: dict[str, Any] = {"result": _days(), "calls": []}

    async def token(session: AsyncSession, kek: object, account: SocialAccount) -> str:
        return "test-key-0000"

    async def fetch(auth: Any, start: date, end: date) -> Any:
        state["calls"].append((start, end))
        return state["result"]

    monkeypatch.setattr(revenue, "access_token_for", token)
    monkeypatch.setattr(yt, "fetch_daily_revenue", fetch)
    return state


async def _counts(factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID) -> int:
    async with factory() as session:
        return int(
            await session.scalar(
                select(func.count())
                .select_from(RevenueEntry)
                .where(RevenueEntry.project_id == project_id)
            )
            or 0
        )


async def test_first_run_inserts_then_same_data_is_unchanged(
    engine: AsyncEngine,
    fixed_clock: None,
    fake_google: dict[str, Any],
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _seed(factory)
    ctx = _ctx(factory, project_id)

    first = await revenue.collect_revenue(ctx, {"project_id": str(project_id)})
    second = await revenue.collect_revenue(ctx, {"project_id": str(project_id)})

    # 2 dias x 3 fluxos (ads, youtube_premium, other)
    assert first["inserted"] == 6
    assert second["unchanged"] == 6
    assert second["inserted"] == 0
    assert await _counts(factory, project_id) == 6
    # primeira coleta: 90 dias; a segunda regrava a partir de D-3
    assert fake_google["calls"][0] == (date(2026, 9, 11), date(2026, 12, 9))
    assert fake_google["calls"][1] == (date(2026, 12, 7), date(2026, 12, 9))


async def test_revised_day_is_updated(
    engine: AsyncEngine,
    fixed_clock: None,
    fake_google: dict[str, Any],
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _seed(factory)
    ctx = _ctx(factory, project_id)
    await revenue.collect_revenue(ctx, {"project_id": str(project_id)})

    fake_google["result"] = _days(ads_on_second="0.95")
    result = await revenue.collect_revenue(ctx, {"project_id": str(project_id)})

    # ads muda e o fluxo `other` (total - ads - premium) muda junto: duas linhas atualizadas
    assert result["updated"] == 2
    assert result["unchanged"] == 4
    async with factory() as session:
        ads = await session.scalar(
            select(RevenueEntry).where(
                RevenueEntry.project_id == project_id,
                RevenueEntry.stream == "ads",
                RevenueEntry.occurred_on == date(2026, 12, 8),
            )
        )
        assert ads is not None
        assert ads.amount == Decimal("0.95")
        assert ads.is_estimated is True


async def test_not_monetized_is_a_normal_state_not_an_error(
    engine: AsyncEngine,
    fixed_clock: None,
    fake_google: dict[str, Any],
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _seed(factory)
    fake_google["result"] = yt.NotMonetized()
    ctx = _ctx(factory, project_id)

    result = await revenue.collect_revenue(ctx, {"project_id": str(project_id)})

    assert result == {"monetized": False}
    assert await _counts(factory, project_id) == 0
    async with factory() as session:
        report = await session.scalar(
            select(StrategyReport).where(
                StrategyReport.project_id == project_id,
                StrategyReport.kind == "monetization",
                StrategyReport.period == "2026-12-10",
            )
        )
    assert report is not None
    assert report.content == {"monetized": False}


async def test_schedule_enqueues_one_collect_per_project_per_day(
    engine: AsyncEngine,
    fixed_clock: None,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, account_id = await _seed_with_account(factory)
    ctx = JobContext(uuid.uuid4(), revenue.SCHEDULE, "test", factory)

    first = await revenue.schedule_revenue(ctx, {})
    second = await revenue.schedule_revenue(ctx, {})

    assert (first, second) == ({"enqueued": 1}, {"enqueued": 0})
    async with factory() as session:
        jobs = (await session.scalars(select(Job).where(Job.type == revenue.COLLECT))).all()
    assert len(jobs) == 1
    assert jobs[0].project_id == project_id
    assert jobs[0].rate_key == youtube_analytics_rate_key(account_id)
    assert jobs[0].rate_key != YOUTUBE_ANALYTICS_RATE_KEY


def test_rate_key_falls_back_to_the_default_without_an_account() -> None:
    assert youtube_analytics_rate_key(None) == YOUTUBE_ANALYTICS_RATE_KEY


async def test_collect_day_follows_the_project_timezone(
    engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
    fake_google: dict[str, Any],
) -> None:
    """01:00 UTC de 29/12 ainda é dia 28 em America/Sao_Paulo."""
    monkeypatch.setattr(revenue, "utcnow", lambda: datetime(2026, 12, 29, 1, 0, tzinfo=UTC))
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _seed(factory)
    fake_google["result"] = yt.NotMonetized()

    await revenue.collect_revenue(_ctx(factory, project_id), {"project_id": str(project_id)})

    async with factory() as session:
        report = await session.scalar(
            select(StrategyReport).where(
                StrategyReport.project_id == project_id, StrategyReport.kind == "monetization"
            )
        )
    assert report is not None
    assert report.period == "2026-12-28"


async def test_collect_without_the_monetary_scope_fails_with_a_clear_reason(
    engine: AsyncEngine,
    fixed_clock: None,
    fake_google: dict[str, Any],
) -> None:
    """Sem o escopo monetário o Google responderia 403, que seria lido como "fora do YPP"."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _seed(factory)
    async with factory() as session:
        account = await session.scalar(
            select(SocialAccount).where(SocialAccount.project_id == project_id)
        )
        assert account is not None
        account.scopes = []
        await session.commit()

    with pytest.raises(PermanentError) as info:
        await revenue.collect_revenue(_ctx(factory, project_id), {"project_id": str(project_id)})

    assert info.value.code == "revenue.scope_missing"
    assert fake_google["calls"] == []
