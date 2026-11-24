"""API de leitura do Analytics (F4-T02a/b) com banco SQLite real e snapshots de fixture."""

import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.production import Production
from autochannel.db.models.publication import Publication
from autochannel.db.models.social_account import SocialAccount


def _project(client: TestClient, slug: str) -> str:
    response = client.post("/api/v1/projects", json={"name": "Canal Analytics", "slug": slug})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _snapshot(
    project: uuid.UUID, publication: uuid.UUID, window: str, views: int, **extra: object
) -> AnalyticsSnapshot:
    fields: dict[str, object] = {
        "views": views,
        "watch_time_min": 10,
        "avg_view_pct": 40.0,
        "subs_gained": 1,
    }
    fields.update(extra)
    return AnalyticsSnapshot(
        id=uuid.uuid4(),
        project_id=project,
        publication_id=publication,
        captured_at=utcnow(),
        window=window,
        **fields,
    )


def _seed(tmp_path: Path, project_id: str) -> dict[str, uuid.UUID]:
    """Duas publicações: uma em 2026-11-02 (período anterior) e outra em 2026-11-10 (atual).

    Views: 100 no período anterior e 112 no atual, então `views_pct` tem de dar 12.0.
    """
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    project = uuid.UUID(project_id)
    now = utcnow()
    ids = {name: uuid.uuid4() for name in ("production", "account", "old", "new")}
    with sessionmaker(engine)() as session, session.begin():
        session.add(
            Production(
                id=ids["production"],
                project_id=project,
                working_title="Sono profundo",
                status="PUBLISHED",
                target_duration_s=300.0,
                created_at=now,
                updated_at=now,
            )
        )
        session.add(
            SocialAccount(
                id=ids["account"],
                project_id=project,
                platform="youtube",
                external_account_id="UC-analytics",
                status="connected",
                connected_at=now,
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()
        session.add(
            Publication(
                id=ids["old"],
                project_id=project,
                production_id=ids["production"],
                social_account_id=ids["account"],
                format="long",
                status="uploaded",
                external_id="vid-old",
                scheduled_at=_day(2026, 11, 2),
                created_at=now,
                updated_at=now,
            )
        )
        session.add(
            Publication(
                id=ids["new"],
                project_id=project,
                production_id=ids["production"],
                social_account_id=ids["account"],
                format="short",
                status="uploaded",
                external_id="vid-new",
                scheduled_at=_day(2026, 11, 10),
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()
        session.add(_snapshot(project, ids["old"], "d28", 100))
        session.add(_snapshot(project, ids["new"], "d7", 112, impressions=1000, ctr=0.05))
    engine.dispose()
    return ids


def _day(year: int, month: int, day: int) -> datetime:
    return datetime(year, month, day, 12, 0, tzinfo=UTC)


def test_summary_compares_views_with_the_previous_period(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client, "canal-analytics")
    _seed(tmp_path, project_id)

    response = api_client.get(
        f"/api/v1/projects/{project_id}/analytics/summary?from=2026-11-08&to=2026-11-14"
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["views"] == 112
    assert body["publications"] == 1
    assert body["deltas"]["views_pct"] == 12.0
    assert body["ctr"] == 0.05
    assert body["period"] == {"from": "2026-11-08", "to": "2026-11-14"}


def test_summary_delta_is_null_without_previous_base(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client, "canal-sem-base")
    _seed(tmp_path, project_id)

    response = api_client.get(
        f"/api/v1/projects/{project_id}/analytics/summary?from=2026-10-01&to=2026-10-07"
    )

    assert response.status_code == 200, response.text
    assert response.json()["views"] == 0
    assert response.json()["deltas"]["views_pct"] is None


def test_series_returns_one_point_per_day_with_zeros(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client, "canal-serie")
    _seed(tmp_path, project_id)

    response = api_client.get(
        f"/api/v1/projects/{project_id}/analytics/series"
        "?metric=views&granularity=day&from=2026-11-09&to=2026-11-11"
    )

    assert response.status_code == 200, response.text
    assert response.json() == [
        {"date": "2026-11-09", "value": 0.0},
        {"date": "2026-11-10", "value": 112.0},
        {"date": "2026-11-11", "value": 0.0},
    ]


def test_publications_sorts_by_views_and_paginates(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client, "canal-tabela")
    _seed(tmp_path, project_id)

    response = api_client.get(
        f"/api/v1/projects/{project_id}/analytics/publications"
        "?from=2026-10-30&to=2026-11-14&sort=views&order=asc&limit=1"
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 2
    assert body["limit"] == 1
    assert body["items"][0]["views"] == 100
    assert body["items"][0]["title"] == "Sono profundo"


def test_invalid_range_is_rejected(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client, "canal-periodo")

    response = api_client.get(
        f"/api/v1/projects/{project_id}/analytics/summary?from=2026-11-10&to=2026-11-01"
    )

    assert response.status_code == 422
    assert response.json()["code"] == "analytics.range_invalid"


def test_retention_aligns_curve_with_scene_markers(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client, "canal-retencao")
    ids = _seed(tmp_path, project_id)
    _seed_retention(tmp_path, project_id, ids)

    response = api_client.get(
        f"/api/v1/projects/{project_id}/productions/{ids['production']}/analytics/retention"
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["duration_s"] == 300.0
    assert [marker["index"] for marker in body["markers"]] == [1, 2, 3]
    scene_two = next(drop for drop in body["drops"] if drop["index"] == 2)
    assert abs(scene_two["drop"] - 0.27) < 1e-9


def _seed_retention(tmp_path: Path, project_id: str, ids: dict[str, uuid.UUID]) -> None:
    """Curva no snapshot d28 do vídeo antigo e um áudio mestre de 300 s com três cenas."""
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    project = uuid.UUID(project_id)
    now = utcnow()
    curve = [[0.0, 1.0], [0.15, 0.82], [0.5, 0.55], [1.0, 0.4]]
    with sessionmaker(engine)() as session, session.begin():
        session.query(AnalyticsSnapshot).filter(
            AnalyticsSnapshot.publication_id == ids["old"]
        ).update({"retention_curve": curve})
        session.add(
            AudioMaster(
                id=uuid.uuid4(),
                project_id=project,
                production_id=ids["production"],
                voiceover_id=uuid.uuid4(),
                duration_s=300.0,
                scene_boundaries=[
                    {"scene_id": str(uuid.uuid4()), "start_s": 0.0, "end_s": 45.0},
                    {"scene_id": str(uuid.uuid4()), "start_s": 45.0, "end_s": 150.0},
                    {"scene_id": str(uuid.uuid4()), "start_s": 150.0, "end_s": 300.0},
                ],
                created_at=now,
                updated_at=now,
            )
        )
    engine.dispose()
