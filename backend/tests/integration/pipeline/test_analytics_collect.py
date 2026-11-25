# ruff: noqa: F811  (o fixture `engine` é reimportado de propósito)
"""Coleta do analytics com banco real e Google simulado (F4-T01): sem rede, sem duplicar."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.integration.pipeline.test_render_segments_job import engine  # noqa: F401

from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.publication import Publication
from autochannel.db.models.social_account import SocialAccount
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import analytics
from autochannel.pipeline import insights as insights_pipeline
from autochannel.publishers.youtube.analytics import YOUTUBE_ANALYTICS_RATE_KEY

NOW = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)


@pytest.fixture
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(analytics, "utcnow", lambda: NOW)


async def _seed(
    factory: async_sessionmaker[AsyncSession], published_at: datetime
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
        production_id = uuid.uuid4()
        session.add(
            Production(
                id=production_id,
                project_id=project.id,
                working_title="Sono",
                status="PUBLISHED",
                target_duration_s=6.0,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        account_id = uuid.uuid4()
        session.add(
            SocialAccount(
                id=account_id,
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
        await session.flush()
        publication_id = uuid.uuid4()
        session.add(
            Publication(
                id=publication_id,
                project_id=project.id,
                production_id=production_id,
                social_account_id=account_id,
                format="long",
                status="uploaded",
                external_id="vid-0001",
                published_at=published_at,
                use_native_schedule=True,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.commit()
        return project.id, publication_id


def _ctx(factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID) -> JobContext:
    return JobContext(uuid.uuid4(), "analytics.schedule", "test", factory, project_id=project_id)


async def test_schedule_enqueues_each_due_window_once(
    engine: AsyncEngine,
    fixed_clock: None,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, _ = await _seed(factory, published_at=NOW - timedelta(days=31))

    first = await analytics.schedule_analytics(_ctx(factory, project_id), {})
    assert first == {"enqueued": 3, "skipped": {"no_published_at": 0}}
    second = await analytics.schedule_analytics(_ctx(factory, project_id), {})
    assert second == {"enqueued": 0, "skipped": {"no_published_at": 0}}
    async with factory() as session:
        total = await session.scalar(
            select(func.count()).select_from(Job).where(Job.type == analytics.COLLECT)
        )
    assert total == 3
    async with factory() as session:
        keys = set(await session.scalars(select(Job.rate_key).where(Job.type == analytics.COLLECT)))
        account_id = await session.scalar(select(SocialAccount.id))
    # chave por conta (F4-T01), no padrão <plataforma>:<id>; o limite vem do prefixo
    assert keys == {f"youtube_analytics:{account_id}"}
    assert YOUTUBE_ANALYTICS_RATE_KEY not in keys


async def test_schedule_waits_two_days_after_the_window_closes(
    engine: AsyncEngine,
    fixed_clock: None,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    # d7 fecha no dia 8 (00:00 UTC do dia 9 já passou), mas o YouTube ainda não fechou os dados.
    project_id, _ = await _seed(factory, published_at=NOW - timedelta(days=9))

    result = await analytics.schedule_analytics(_ctx(factory, project_id), {})

    assert result["enqueued"] == 1  # só d1; d7 espera o atraso de 2 dias
    async with factory() as session:
        payloads = [
            job.payload["window"]
            for job in await session.scalars(select(Job).where(Job.type == analytics.COLLECT))
        ]
    assert payloads == ["d1"]


async def test_collect_twice_keeps_one_snapshot_row(
    engine: AsyncEngine,
    fixed_clock: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, publication_id = await _seed(factory, published_at=NOW - timedelta(days=8))
    calls: list[str] = []

    async def token(session: AsyncSession, ctx: JobContext, account: SocialAccount) -> str:
        return "test-key-0000"

    async def fetch(
        external_id: str, published_at: datetime, window: str, tok: str, **_: Any
    ) -> dict[str, Any]:
        calls.append(window)
        return {
            "views": 1240,
            "watch_time_min": 3110.0,
            "avg_view_duration_s": 150.0,
            "avg_view_pct": 0.41,
            "likes": 10,
            "comments": 2,
            "shares": 1,
            "subs_gained": 4,
            "impressions": 9000,
            "ctr": 0.05,
            "retention_curve": [1.0, 0.8, 0.6],
        }

    monkeypatch.setattr(analytics, "_token_for", token)
    monkeypatch.setattr(analytics, "_fetch", fetch)
    ctx = JobContext(uuid.uuid4(), analytics.COLLECT, "test", factory, project_id=project_id)
    payload = {"publication_id": str(publication_id), "window": "d7"}

    await analytics.collect_analytics(ctx, payload)
    await analytics.collect_analytics(ctx, payload)

    assert calls == ["d7", "d7"]
    async with factory() as session:
        rows = (
            await session.scalars(
                select(AnalyticsSnapshot).where(AnalyticsSnapshot.publication_id == publication_id)
            )
        ).all()
    assert len(rows) == 1
    assert rows[0].window == "d7"
    assert rows[0].views == 1240
    assert rows[0].retention_curve == [1.0, 0.8, 0.6]


async def test_collect_refuses_an_unpublished_video(
    engine: AsyncEngine,
    fixed_clock: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from autochannel.jobs.errors import PermanentError

    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, publication_id = await _seed(factory, published_at=None)  # type: ignore[arg-type]
    ctx = JobContext(uuid.uuid4(), analytics.COLLECT, "test", factory, project_id=project_id)
    with pytest.raises(PermanentError) as info:
        await analytics.collect_analytics(
            ctx, {"publication_id": str(publication_id), "window": "d1"}
        )
    assert info.value.code == "analytics.not_published"


async def test_schedule_skips_publication_without_real_date(
    engine: AsyncEngine,
    fixed_clock: None,
) -> None:
    """Publicação antiga sem `published_at` não é coletada e o motivo fica no resultado."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, _ = await _seed(factory, published_at=None)  # type: ignore[arg-type]

    result = await analytics.schedule_analytics(_ctx(factory, project_id), {})

    assert result == {"enqueued": 0, "skipped": {"no_published_at": 1}}
    async with factory() as session:
        total = await session.scalar(
            select(func.count()).select_from(Job).where(Job.type == analytics.COLLECT)
        )
    assert total == 0


async def _collect_with_curve(
    factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
    project_id: uuid.UUID,
    publication_id: uuid.UUID,
    window: str,
    curve: list[float] | None,
) -> None:
    async def token(session: AsyncSession, ctx: JobContext, account: SocialAccount) -> str:
        return "test-key-0000"

    async def fetch(
        external_id: str, published_at: datetime, win: str, tok: str, **_: Any
    ) -> dict[str, Any]:
        return {
            "views": 100,
            "watch_time_min": 10.0,
            "avg_view_duration_s": 5.0,
            "avg_view_pct": 0.3,
            "likes": 0,
            "comments": 0,
            "shares": 0,
            "subs_gained": 0,
            "impressions": 0,
            "ctr": 0.0,
            "retention_curve": curve,
        }

    monkeypatch.setattr(analytics, "_token_for", token)
    monkeypatch.setattr(analytics, "_fetch", fetch)
    ctx = JobContext(uuid.uuid4(), analytics.COLLECT, "test", factory, project_id=project_id)
    await analytics.collect_analytics(
        ctx, {"publication_id": str(publication_id), "window": window}
    )


async def _count_insight_jobs(factory: async_sessionmaker[AsyncSession]) -> int:
    async with factory() as session:
        return int(
            await session.scalar(
                select(func.count()).select_from(Job).where(Job.type == insights_pipeline.JOB_TYPE)
            )
            or 0
        )


async def test_collect_d7_twice_enqueues_one_insights_job(
    engine: AsyncEngine,
    fixed_clock: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, publication_id = await _seed(factory, published_at=NOW - timedelta(days=8))

    await _collect_with_curve(
        factory, monkeypatch, project_id, publication_id, "d7", [1.0, 0.8, 0.6]
    )
    await _collect_with_curve(
        factory, monkeypatch, project_id, publication_id, "d7", [1.0, 0.8, 0.6]
    )

    assert await _count_insight_jobs(factory) == 1
    async with factory() as session:
        job = await session.scalar(select(Job).where(Job.type == insights_pipeline.JOB_TYPE))
    assert job is not None
    assert job.payload == {"publication_id": str(publication_id)}
    assert job.project_id == project_id


async def test_collect_without_curve_or_not_d7_enqueues_no_insights(
    engine: AsyncEngine,
    fixed_clock: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, publication_id = await _seed(factory, published_at=NOW - timedelta(days=8))

    await _collect_with_curve(factory, monkeypatch, project_id, publication_id, "d7", None)
    await _collect_with_curve(factory, monkeypatch, project_id, publication_id, "d1", [1.0])

    assert await _count_insight_jobs(factory) == 0


def _series_fetch(values: list[int]) -> Any:
    """Consulta falsa que devolve `views` diferentes a cada chamada (na ordem de `values`)."""
    remaining = list(values)

    async def fetch(
        external_id: str, published_at: datetime, window: str, tok: str, **_: Any
    ) -> dict[str, Any]:
        return {
            "views": remaining.pop(0),
            "watch_time_min": 1.0,
            "avg_view_duration_s": 1.0,
            "avg_view_pct": 0.1,
            "likes": 0,
            "comments": 0,
            "shares": 0,
            "subs_gained": 0,
            "impressions": 0,
            "ctr": 0.0,
            "retention_curve": None,
        }

    return fetch


async def _collect(
    monkeypatch: pytest.MonkeyPatch,
    factory: async_sessionmaker[AsyncSession],
    project_id: uuid.UUID,
    publication_id: uuid.UUID,
    window: str,
    fetch: Any,
) -> None:
    async def token(session: AsyncSession, ctx: JobContext, account: SocialAccount) -> str:
        return "test-key-0000"

    monkeypatch.setattr(analytics, "_token_for", token)
    monkeypatch.setattr(analytics, "_fetch", fetch)
    ctx = JobContext(uuid.uuid4(), analytics.COLLECT, "test", factory, project_id=project_id)
    await analytics.collect_analytics(
        ctx, {"publication_id": str(publication_id), "window": window}
    )


async def _snapshots(
    factory: async_sessionmaker[AsyncSession], publication_id: uuid.UUID
) -> list[AnalyticsSnapshot]:
    async with factory() as session:
        rows = await session.scalars(
            select(AnalyticsSnapshot)
            .where(AnalyticsSnapshot.publication_id == publication_id)
            .order_by(AnalyticsSnapshot.window)
        )
        return list(rows.all())


async def test_second_collect_of_same_window_keeps_the_latest_values(
    engine: AsyncEngine,
    fixed_clock: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, publication_id = await _seed(factory, published_at=NOW - timedelta(days=8))

    fetch = _series_fetch([100, 2500])
    await _collect(monkeypatch, factory, project_id, publication_id, "d7", fetch)
    await _collect(monkeypatch, factory, project_id, publication_id, "d7", fetch)

    rows = await _snapshots(factory, publication_id)
    assert len(rows) == 1
    assert rows[0].window == "d7"
    assert rows[0].views == 2500


async def test_different_windows_make_different_rows(
    engine: AsyncEngine,
    fixed_clock: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, publication_id = await _seed(factory, published_at=NOW - timedelta(days=8))

    fetch = _series_fetch([10, 70])
    await _collect(monkeypatch, factory, project_id, publication_id, "d1", fetch)
    await _collect(monkeypatch, factory, project_id, publication_id, "d7", fetch)

    rows = await _snapshots(factory, publication_id)
    assert [(row.window, row.views) for row in rows] == [("d1", 10), ("d7", 70)]


async def test_concurrent_collects_of_same_window_leave_one_row(
    engine: AsyncEngine,
    fixed_clock: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Duas coletas da mesma janela ao mesmo tempo: o upsert atômico não erra nem duplica."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, publication_id = await _seed(factory, published_at=NOW - timedelta(days=8))

    fetch = _series_fetch([300, 400])
    await asyncio.gather(
        _collect(monkeypatch, factory, project_id, publication_id, "d7", fetch),
        _collect(monkeypatch, factory, project_id, publication_id, "d7", fetch),
    )

    rows = await _snapshots(factory, publication_id)
    assert len(rows) == 1
    assert rows[0].views in (300, 400)


async def test_retry_after_failed_second_query_does_not_count_quota_twice(
    engine: AsyncEngine,
    fixed_clock: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Falha na 2ª consulta: só a 1ª fica contada. O retry bem-sucedido soma as 3 suas, sem
    recontar a que já tinha sido feita (1 + 3 = 4, nunca 6)."""
    from autochannel.jobs.errors import RetryableError
    from autochannel.publishers import quota
    from autochannel.publishers.youtube import analytics as yt_client

    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, publication_id = await _seed(factory, published_at=NOW - timedelta(days=8))
    state = {"calls": 0, "fail_second": True}

    async def token(session: AsyncSession, ctx: JobContext, account: SocialAccount) -> str:
        return "test-key-0000"

    async def fake_query(auth: Any, params: dict[str, str]) -> dict[str, Any]:
        state["calls"] += 1
        if state["fail_second"] and state["calls"] == 2:
            raise RetryableError("youtube.analytics_unavailable", "503 simulado")
        return {"columnHeaders": [], "rows": []}

    async def used() -> int:
        async with factory() as session:
            return await quota.used_today(session, quota.YOUTUBE_ANALYTICS, NOW)

    monkeypatch.setattr(analytics, "_token_for", token)
    monkeypatch.setattr(yt_client, "query_report", fake_query)
    ctx = JobContext(uuid.uuid4(), analytics.COLLECT, "test", factory, project_id=project_id)
    payload = {"publication_id": str(publication_id), "window": "d7"}

    with pytest.raises(RetryableError):
        await analytics.collect_analytics(ctx, payload)
    assert await used() == 1

    state["fail_second"] = False
    await analytics.collect_analytics(ctx, payload)
    assert await used() == 4


async def test_schedule_requeues_a_window_whose_job_died(
    engine: AsyncEngine,
    fixed_clock: None,
) -> None:
    """Job `dead` libera a chave: a próxima passada enfileira a janela de novo."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, _ = await _seed(factory, published_at=NOW - timedelta(days=31))
    await analytics.schedule_analytics(_ctx(factory, project_id), {})
    async with factory() as session:
        for job in await session.scalars(select(Job).where(Job.type == analytics.COLLECT)):
            job.status = "dead"
        await session.commit()

    result = await analytics.schedule_analytics(_ctx(factory, project_id), {})

    assert result["enqueued"] == 3
    async with factory() as session:
        queued = await session.scalar(
            select(func.count()).select_from(Job).where(Job.status == "queued")
        )
    assert queued == 3


async def test_revoked_token_keeps_the_revoked_mark_after_the_job_fails(
    engine: AsyncEngine,
    fixed_clock: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from autochannel.jobs.errors import PermanentError

    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, publication_id = await _seed(factory, published_at=NOW - timedelta(days=8))

    async def revoking(session: AsyncSession, kek: Any, account: SocialAccount) -> str:
        account.status = "revoked"  # o que `access_token_for` faz antes de levantar
        await session.flush()
        raise PermanentError("youtube.token_revoked", "revogado")

    monkeypatch.setattr(analytics, "access_token_for", revoking)
    ctx = JobContext(
        uuid.uuid4(),
        analytics.COLLECT,
        "test",
        factory,
        project_id=project_id,
        kek=object(),  # type: ignore[arg-type]
    )
    with pytest.raises(PermanentError):
        await analytics.collect_analytics(
            ctx, {"publication_id": str(publication_id), "window": "d7"}
        )

    async with factory() as session:
        status = await session.scalar(select(SocialAccount.status))
    assert status == "revoked"

    # e a conta revogada é barrada antes de tentar o token
    with pytest.raises(PermanentError) as info:
        await analytics.collect_analytics(
            ctx, {"publication_id": str(publication_id), "window": "d7"}
        )
    assert info.value.code == "analytics.account_disconnected"


async def test_collect_ignores_a_publication_of_another_project(
    engine: AsyncEngine,
    fixed_clock: None,
) -> None:
    from autochannel.jobs.errors import PermanentError

    factory = async_sessionmaker(engine, expire_on_commit=False)
    _, publication_id = await _seed(factory, published_at=NOW - timedelta(days=8))
    ctx = JobContext(uuid.uuid4(), analytics.COLLECT, "test", factory, project_id=uuid.uuid4())
    with pytest.raises(PermanentError) as info:
        await analytics.collect_analytics(
            ctx, {"publication_id": str(publication_id), "window": "d7"}
        )
    assert info.value.code == "analytics.not_published"
