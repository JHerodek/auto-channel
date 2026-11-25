"""API do analytics (F4-T02a) com banco real: somas, deltas e isolamento por projeto."""

import asyncio
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.ext.asyncio import async_sessionmaker

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings
from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.production import Production
from autochannel.db.models.publication import Publication
from autochannel.db.models.social_account import SocialAccount
from tests.conftest import LOCAL_BASE_URL

CAPTURED = datetime(2026, 12, 1, tzinfo=UTC)


@pytest.fixture
def analytics_client(
    tmp_path: Path, local_security: SecuritySettings
) -> Iterator[tuple[TestClient, Path]]:
    db_file = tmp_path / "analytics-api.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    app = create_app(
        local_security,
        engine=create_engine(f"sqlite+aiosqlite:///{db_file}"),
        run_worker=False,
    )
    with TestClient(app, base_url=LOCAL_BASE_URL) as client:
        client.cookies.set("ac_token", local_security.token)
        yield client, db_file


def _publication(
    project_id: str,
    db_file: Path,
    *,
    published: datetime,
    views: int,
    impressions: int = 1000,
    ctr: float = 0.05,
) -> None:
    """Grava uma publicação com um snapshot d7 (seed direto no banco; a API não cria vídeos)."""

    async def run() -> None:
        engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
        factory = async_sessionmaker(engine, expire_on_commit=False)
        pid = uuid.UUID(project_id)
        async with factory() as session:
            production_id = uuid.uuid4()
            account_id = uuid.uuid4()
            session.add(
                Production(
                    id=production_id,
                    project_id=pid,
                    working_title="Vídeo",
                    status="published",
                    target_duration_s=60.0,
                    created_at=CAPTURED,
                    updated_at=CAPTURED,
                )
            )
            session.add(
                SocialAccount(
                    id=account_id,
                    project_id=pid,
                    platform="youtube",
                    external_account_id=f"UC-{account_id.hex[:8]}",
                    status="connected",
                    connected_at=CAPTURED,
                    extra={},
                    created_at=CAPTURED,
                    updated_at=CAPTURED,
                )
            )
            await session.flush()
            publication_id = uuid.uuid4()
            session.add(
                Publication(
                    id=publication_id,
                    project_id=pid,
                    production_id=production_id,
                    social_account_id=account_id,
                    format="long",
                    status="uploaded",
                    external_id=f"vid-{publication_id.hex[:6]}",
                    published_at=published,
                    use_native_schedule=True,
                    created_at=CAPTURED,
                    updated_at=CAPTURED,
                )
            )
            await session.flush()
            session.add(
                AnalyticsSnapshot(
                    id=uuid.uuid4(),
                    project_id=pid,
                    publication_id=publication_id,
                    window="d7",
                    captured_at=CAPTURED,
                    views=views,
                    watch_time_min=10.0,
                    avg_view_duration_s=60.0,
                    avg_view_pct=0.4,
                    impressions=impressions,
                    ctr=ctr,
                    likes=0,
                    comments=0,
                    shares=0,
                    subs_gained=2,
                    retention_curve=None,
                    created_at=CAPTURED,
                    updated_at=CAPTURED,
                )
            )
            await session.commit()
        await engine.dispose()

    asyncio.run(run())


def _project(client: TestClient) -> str:
    response = client.post("/api/v1/projects", json={"name": "Canal Analytics"})
    assert response.status_code == 201
    project_id: str = response.json()["id"]
    return project_id


def test_summary_compares_with_the_previous_period_of_the_same_size(
    analytics_client: tuple[TestClient, Path],
) -> None:
    client, db_file = analytics_client
    project_id = _project(client)
    _publication(project_id, db_file, published=datetime(2026, 11, 5, 12, tzinfo=UTC), views=100)
    _publication(project_id, db_file, published=datetime(2026, 11, 20, 12, tzinfo=UTC), views=112)

    response = client.get(
        f"/api/v1/projects/{project_id}/analytics/summary",
        params={"from": "2026-11-15", "to": "2026-11-28"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["views"] == 112
    assert body["deltas"]["views_pct"] == 12.0
    assert body["estimated"] is True


def test_series_groups_views_by_publication_day(analytics_client: tuple[TestClient, Path]) -> None:
    client, db_file = analytics_client
    project_id = _project(client)
    _publication(project_id, db_file, published=datetime(2026, 11, 20, 9, tzinfo=UTC), views=30)
    _publication(project_id, db_file, published=datetime(2026, 11, 20, 18, tzinfo=UTC), views=12)

    response = client.get(
        f"/api/v1/projects/{project_id}/analytics/series",
        params={"from": "2026-11-15", "to": "2026-11-28", "metric": "views"},
    )

    assert response.json() == [{"date": "2026-11-20", "value": 42.0}]


def test_publications_are_sorted_by_views(analytics_client: tuple[TestClient, Path]) -> None:
    client, db_file = analytics_client
    project_id = _project(client)
    _publication(project_id, db_file, published=datetime(2026, 11, 20, 9, tzinfo=UTC), views=5)
    _publication(project_id, db_file, published=datetime(2026, 11, 21, 9, tzinfo=UTC), views=50)

    response = client.get(
        f"/api/v1/projects/{project_id}/analytics/publications",
        params={"from": "2026-11-15", "to": "2026-11-28", "sort": "views"},
    )

    views = [item["views"] for item in response.json()["items"]]
    assert views == [50, 5]


def test_publications_carry_the_production_title(analytics_client: tuple[TestClient, Path]) -> None:
    client, db_file = analytics_client
    project_id = _project(client)
    _publication(project_id, db_file, published=datetime(2026, 11, 20, 9, tzinfo=UTC), views=5)

    response = client.get(
        f"/api/v1/projects/{project_id}/analytics/publications",
        params={"from": "2026-11-15", "to": "2026-11-28"},
    )

    item = response.json()["items"][0]
    assert item["title"] == "Vídeo"
    assert item["external_id"].startswith("vid-")


def test_empty_range_returns_zeros_and_inverted_range_is_refused(
    analytics_client: tuple[TestClient, Path],
) -> None:
    client, _ = analytics_client
    project_id = _project(client)
    base = f"/api/v1/projects/{project_id}/analytics/summary"

    empty = client.get(base, params={"from": "2026-11-15", "to": "2026-11-28"}).json()
    assert empty["views"] == 0
    assert empty["deltas"]["views_pct"] is None

    inverted = client.get(base, params={"from": "2026-11-28", "to": "2026-11-15"})
    assert inverted.status_code == 422


def test_retention_without_snapshots_or_audio_is_empty(
    analytics_client: tuple[TestClient, Path],
) -> None:
    client, _ = analytics_client
    project_id = _project(client)
    production_id = uuid.uuid4()

    response = client.get(
        f"/api/v1/projects/{project_id}/analytics/productions/{production_id}/retention"
    )

    assert response.status_code == 200
    assert response.json() == {"curve": [], "markers": [], "drops": [], "estimated": True}
