"""Coleta de monetização com banco real e Google simulado (F4-T07): sem rede, sem duplicar."""

# ruff: noqa: F811  (o fixture `engine` é reimportado de propósito)

import uuid
from datetime import UTC, datetime
from typing import Any, cast

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.integration.pipeline.test_render_segments_job import engine  # noqa: F401

from autochannel.db.models.project import Project
from autochannel.db.models.social_account import SocialAccount
from autochannel.db.models.strategy_report import StrategyReport
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.registry import JobContext
from autochannel.pipeline.strategy import monetization
from autochannel.publishers import quota
from autochannel.publishers.youtube import analytics as yt

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)


async def _seed(factory: async_sessionmaker[AsyncSession]) -> uuid.UUID:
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
        session.add(
            SocialAccount(
                id=uuid.uuid4(),
                project_id=project.id,
                platform="youtube",
                external_account_id="UC-canal",
                status="connected",
                connected_at=NOW,
                extra={},
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.commit()
        return project.id


def _fake_report(params: dict[str, str]) -> dict[str, Any]:
    if params["startDate"] == "2025-11-24":  # janela de 365 dias: 4000 h
        columns = ["estimatedMinutesWatched"]
        row: list[float] = [240_000]
    else:  # janela de 28 dias: +40 inscritos, 0 saídas, 150 h
        columns = ["subscribersGained", "subscribersLost", "estimatedMinutesWatched"]
        row = [40, 0, 9_000]
    return {"columnHeaders": [{"name": name} for name in columns], "rows": [row]}


@pytest.fixture
def patched(monkeypatch: pytest.MonkeyPatch) -> None:
    async def token(session: AsyncSession, kek: object, account: SocialAccount) -> str:
        return "test-key-0000"

    async def query_report(auth: yt.AnalyticsAuth, params: dict[str, str]) -> dict[str, Any]:
        return _fake_report(params)

    async def subscribers(token_value: str) -> int:
        return 640

    monkeypatch.setattr(monetization, "utcnow", lambda: NOW)
    monkeypatch.setattr(monetization, "access_token_for", token)
    monkeypatch.setattr(yt, "query_report", query_report)
    monkeypatch.setattr(yt, "fetch_subscriber_count", subscribers)


def _ctx(factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID) -> JobContext:
    return JobContext(
        uuid.uuid4(),
        monetization.COLLECT,
        "test",
        factory,
        project_id=project_id,
        kek=cast(Any, object()),
    )


async def test_collect_stores_one_report_per_day(engine: AsyncEngine, patched: None) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _seed(factory)
    ctx = _ctx(factory, project_id)

    first = await monetization.collect_monetization(ctx, {"project_id": str(project_id)})
    second = await monetization.collect_monetization(ctx, {"project_id": str(project_id)})

    assert first == second == {"period": "2026-11-24", "subscribers": 640}
    async with factory() as session:
        count = await session.scalar(
            select(func.count())
            .select_from(StrategyReport)
            .where(
                StrategyReport.project_id == project_id,
                StrategyReport.kind == "monetization",
            )
        )
        report = await session.scalar(
            select(StrategyReport).where(StrategyReport.kind == "monetization")
        )
    assert count == 1
    assert report is not None
    assert report.content["subscribers"] == 640
    assert report.content["watch_hours_12m"] == 4000.0
    assert report.content["subs_growth_28d"] == 40
    assert report.content["hours_growth_28d"] == 150.0
    assert report.content["estimated"] is True


async def test_collect_without_channel_is_permanent(engine: AsyncEngine, patched: None) -> None:
    from autochannel.jobs.errors import PermanentError

    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        project = Project(
            id=uuid.uuid4(),
            name="Sem canal",
            slug=f"sem-{uuid.uuid4().hex[:6]}",
            language="pt-BR",
            timezone="America/Sao_Paulo",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(project)
        await session.commit()
        project_id = project.id

    with pytest.raises(PermanentError):
        await monetization.collect_monetization(
            _ctx(factory, project_id), {"project_id": str(project_id)}
        )


async def test_collect_charges_channels_list_to_the_data_api_rule(
    engine: AsyncEngine,
    patched: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Duas consultas de Analytics e 1 unidade de channels.list na regra da Data API (YOUTUBE),
    nunca na regra do Analytics."""
    charged: list[tuple[str, str, int]] = []
    original_reserve = quota.reserve_once

    async def spy(
        session: AsyncSession, rule: quota.QuotaRule, operation: str, **kwargs: Any
    ) -> Any:
        charged.append((rule.platform, operation, kwargs["count"]))
        return await original_reserve(session, rule, operation, **kwargs)

    monkeypatch.setattr(quota, "reserve_once", spy)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _seed(factory)

    await monetization.collect_monetization(
        _ctx(factory, project_id), {"project_id": str(project_id)}
    )

    assert charged == [
        ("youtube_analytics", "reports.query", 2),
        ("youtube", "channels.list", 1),
    ]


async def test_retry_does_not_reserve_the_quota_again(
    engine: AsyncEngine,
    patched: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Falha na 2ª consulta e retentativa do mesmo job: cada unidade é reservada uma vez só."""
    from sqlalchemy import func, select

    from autochannel.db.models.usage_record import UsageRecord
    from autochannel.jobs.errors import RetryableError

    state = {"calls": 0}

    async def flaky(auth: yt.AnalyticsAuth, params: dict[str, str]) -> dict[str, Any]:
        state["calls"] += 1
        if state["calls"] == 2:
            raise RetryableError("youtube.analytics_unavailable", "503 simulado")
        return _fake_report(params)

    monkeypatch.setattr(yt, "query_report", flaky)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _seed(factory)
    ctx = _ctx(factory, project_id)  # o mesmo job (mesmo job_id) nas duas tentativas

    with pytest.raises(RetryableError):
        await monetization.collect_monetization(ctx, {"project_id": str(project_id)})
    await monetization.collect_monetization(ctx, {"project_id": str(project_id)})

    async with factory() as session:
        rows = (
            await session.execute(
                select(UsageRecord.provider, func.sum(UsageRecord.quantity)).group_by(
                    UsageRecord.provider
                )
            )
        ).all()
    assert {provider: int(total) for provider, total in rows} == {
        "youtube_analytics": 2,
        "youtube": 1,
    }


async def test_account_needing_reconnect_is_not_used(engine: AsyncEngine, patched: None) -> None:
    from sqlalchemy import update

    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _seed(factory)
    async with factory() as session:
        await session.execute(update(SocialAccount).values(status="needs_reconnect"))
        await session.commit()

    with pytest.raises(PermanentError) as info:
        await monetization.collect_monetization(
            _ctx(factory, project_id), {"project_id": str(project_id)}
        )
    assert info.value.code == "monetization.no_channel"
