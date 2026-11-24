"""Coleta do YouTube Analytics com banco SQLite real e Analytics falsa (F4-T01): sem rede."""

import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.api.events import EventBus
from autochannel.db.base import Base, utcnow
from autochannel.db.engine import create_engine
from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.publication import Publication
from autochannel.db.models.social_account import SocialAccount
from autochannel.db.models.usage_record import UsageRecord
from autochannel.domain.project import ProjectStatus
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import analytics

PUBLISHED_DAYS_AGO = 29
FAKE_CHANNEL = "UC-canal"


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "analytics.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def _seed(factory: async_sessionmaker[AsyncSession]) -> uuid.UUID:
    """Canal ativo e uma publicação `uploaded` (vídeo `vid-1`) publicada há 29 dias."""
    now = utcnow()
    published = now - timedelta(days=PUBLISHED_DAYS_AGO)
    async with factory() as session:
        project = Project(
            id=uuid.uuid4(),
            name="Canal Sono",
            slug="canal-sono",
            language="pt-BR",
            timezone="America/Sao_Paulo",
            status=ProjectStatus.ACTIVE,
            created_at=now,
            updated_at=now,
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
                target_duration_s=300.0,
                created_at=now,
                updated_at=now,
            )
        )
        account_id = uuid.uuid4()
        session.add(
            SocialAccount(
                id=account_id,
                project_id=project.id,
                platform="youtube",
                external_account_id=FAKE_CHANNEL,
                status="connected",
                connected_at=now,
                created_at=now,
                updated_at=now,
            )
        )
        await session.flush()
        session.add(
            Publication(
                id=uuid.UUID(PUBLICATION_ID),
                project_id=project.id,
                production_id=production_id,
                social_account_id=account_id,
                format="long",
                status="uploaded",
                external_id="vid-1",
                use_native_schedule=False,
                comments_disabled=False,
                created_at=published,
                updated_at=published,
            )
        )
        await session.commit()
        return project.id


PUBLICATION_ID = "00000000-0000-4000-8000-000000000001"


def _report(request: httpx.Request) -> httpx.Response:
    """Analytics falsa: roteia pela dimensão e pelas métricas pedidas, como o `reports.query`."""
    params = request.url.params
    if params["dimensions"] == "elapsedVideoTimeRatio":
        columns = ["elapsedVideoTimeRatio", "audienceWatchRatio", "relativeRetentionPerformance"]
        rows: list[list[Any]] = [[0.1, 0.9, 0.5], [0.5, 0.55, 0.4]]
    elif "impressions" in params["metrics"]:
        columns = ["impressions", "impressionsClickThroughRate"]
        rows = [[5000, 0.042]]
    else:
        columns = ["views", "estimatedMinutesWatched", "averageViewDuration", "likes"]
        rows = [[1240, 3110, 151.0, 80]]
    return httpx.Response(
        200,
        json={"columnHeaders": [{"name": name} for name in columns], "rows": rows},
    )


def _patch_external(monkeypatch: pytest.MonkeyPatch) -> None:
    async def token(session: AsyncSession, ctx: JobContext, account: SocialAccount) -> str:
        return "tok-falso"

    monkeypatch.setattr(analytics, "_access_token", token)
    monkeypatch.setattr(
        analytics,
        "_http_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(_report)),
    )


def _ctx(
    factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID, job: str, bus: EventBus
) -> JobContext:
    return JobContext(
        uuid.uuid4(),
        job,
        "test",
        factory,
        project_id=project_id,
        event_bus=bus,
        allow_fake=True,
    )


async def _collect_jobs(factory: async_sessionmaker[AsyncSession]) -> list[Job]:
    async with factory() as session:
        return list(
            (await session.scalars(select(Job).where(Job.type == analytics.COLLECT_JOB))).all()
        )


async def test_schedule_queues_three_windows_then_nothing_new(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _seed(factory)
    bus = EventBus()

    first = await analytics.schedule_collections(
        _ctx(factory, project_id, analytics.SCHEDULE_JOB, bus), {}
    )
    assert first == {"enqueued": 3}
    assert len(await _collect_jobs(factory)) == 3

    second = await analytics.schedule_collections(
        _ctx(factory, project_id, analytics.SCHEDULE_JOB, bus), {}
    )
    assert second == {"enqueued": 0}
    assert len(await _collect_jobs(factory)) == 3


async def test_collect_twice_keeps_one_snapshot_row(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _seed(factory)
    _patch_external(monkeypatch)
    bus = EventBus()
    payload = {"publication_id": PUBLICATION_ID, "window": "d1"}

    await analytics.collect_analytics(
        _ctx(factory, project_id, analytics.COLLECT_JOB, bus), payload
    )
    await analytics.collect_analytics(
        _ctx(factory, project_id, analytics.COLLECT_JOB, bus), payload
    )

    async with factory() as session:
        snapshots = list(
            (
                await session.scalars(
                    select(AnalyticsSnapshot).where(
                        AnalyticsSnapshot.publication_id == uuid.UUID(PUBLICATION_ID)
                    )
                )
            ).all()
        )
        assert len(snapshots) == 1
        assert snapshots[0].window == "d1"
        assert snapshots[0].views == 1240
        assert snapshots[0].impressions == 5000
        assert snapshots[0].ctr == pytest.approx(0.042)
        assert snapshots[0].retention_curve == [[0.1, 0.9], [0.5, 0.55]]

        units = (
            await session.scalars(
                select(UsageRecord.quantity).where(UsageRecord.provider == "youtube_analytics")
            )
        ).all()
        assert sum(float(unit) for unit in units) == 6  # 3 consultas x 2 coletas

    assert bus.last_id == 2  # um evento analytics.updated por coleta
