"""API de horários (F4-T05): heatmap, sugestões e isolamento por projeto, com banco real."""

import asyncio
import uuid
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from autochannel.db.engine import create_engine
from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.production import Production
from autochannel.db.models.publication import Publication
from autochannel.db.models.social_account import SocialAccount

CAPTURED = datetime(2026, 11, 24, tzinfo=UTC)
SAO_PAULO = ZoneInfo("America/Sao_Paulo")


def _project(client: TestClient) -> str:
    response = client.post("/api/v1/projects", json={"name": "Canal Horarios"})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _seed(
    db_file: Path,
    project_id: str,
    posts: list[tuple[datetime, int]],
    fmt: str = "long",
) -> None:
    """Uma publicação por post, cada uma com snapshot d7 (seed direto no banco)."""

    async def run() -> None:
        engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
        factory = async_sessionmaker(engine, expire_on_commit=False)
        pid = uuid.UUID(project_id)
        async with factory() as session:
            account_id = uuid.uuid4()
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
            for published, views in posts:
                production_id = uuid.uuid4()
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
                await session.flush()
                publication_id = uuid.uuid4()
                session.add(
                    Publication(
                        id=publication_id,
                        project_id=pid,
                        production_id=production_id,
                        social_account_id=account_id,
                        format=fmt,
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
                        watch_time_min=1.0,
                        avg_view_duration_s=30.0,
                        avg_view_pct=0.5,
                        impressions=100,
                        ctr=0.05,
                        likes=0,
                        comments=0,
                        shares=0,
                        subs_gained=0,
                        retention_curve=None,
                        created_at=CAPTURED,
                        updated_at=CAPTURED,
                    )
                )
            await session.commit()
        await engine.dispose()

    asyncio.run(run())


def _seed_two_accounts(db_file: Path, project_id: str, published: datetime, views: int) -> None:
    """Uma produção publicada em duas contas, com views diferentes por publicação."""

    async def run() -> None:
        engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
        factory = async_sessionmaker(engine, expire_on_commit=False)
        pid = uuid.UUID(project_id)
        async with factory() as session:
            production_id = uuid.uuid4()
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
            await session.flush()
            for offset in (0, 200):
                account_id = uuid.uuid4()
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
                        views=views + offset,
                        watch_time_min=1.0,
                        avg_view_duration_s=30.0,
                        avg_view_pct=0.5,
                        impressions=100,
                        ctr=0.05,
                        likes=0,
                        comments=0,
                        shares=0,
                        subs_gained=0,
                        retention_curve=None,
                        created_at=CAPTURED,
                        updated_at=CAPTURED,
                    )
                )
            await session.commit()
        await engine.dispose()

    asyncio.run(run())


def _local(year: int, month: int, day: int, hour: int) -> datetime:
    return datetime(year, month, day, hour, tzinfo=SAO_PAULO).astimezone(UTC)


def _history() -> list[tuple[datetime, int]]:
    """8 posts com 50 dias de história; quinta 19h tem a maior média (240)."""
    return [
        (_local(2026, 10, 8, 19), 240),
        (_local(2026, 10, 15, 19), 240),
        (_local(2026, 10, 6, 12), 100),
        (_local(2026, 10, 13, 12), 140),
        (_local(2026, 10, 20, 12), 120),
        (_local(2026, 10, 6, 18), 110),
        (_local(2026, 10, 13, 18), 110),
        (_local(2026, 10, 5, 9), 999),  # célula com 1 post: não entra na sugestão
    ]


def test_empty_project_returns_niche_defaults_and_blank_matrix(api_client: TestClient) -> None:
    project_id = _project(api_client)
    response = api_client.get(f"/api/v1/projects/{project_id}/strategy/posting-times")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["sample_size"] == 0
    assert body["source"] == "niche_default"
    assert len(body["matrix"]) == 7
    assert all(len(row) == 24 for row in body["matrix"])
    assert all(cell is None for row in body["matrix"] for cell in row)
    assert len(body["suggestions"]) == 3
    assert {slot["source"] for slot in body["suggestions"]} == {"niche_default"}


def test_own_data_matrix_counts_and_future_suggestions(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    _seed(tmp_path / "api.db", project_id, _history())
    now = datetime.now(UTC)

    response = api_client.get(f"/api/v1/projects/{project_id}/strategy/posting-times")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["sample_size"] == 8
    assert body["source"] == "own_data"
    # A matriz normaliza pelo maior valor, mesmo de célula com 1 post (segunda 9h, 999 views).
    assert body["matrix"][0][9] == 1.0
    assert body["matrix"][3][19] == pytest.approx(240 / 999)
    # Média bruta e contagem são as da célula, sem normalização.
    assert body["mean_views"][3][19] == 240
    assert body["counts"][3][19] == 2
    assert body["counts"][0][9] == 1
    for slot in body["suggestions"]:
        assert datetime.fromisoformat(slot["starts_at"]) > now
        assert len(slot["local_time"]) == 16  # AAAA-MM-DDTHH:mm, no fuso do projeto
    assert body["suggestions"][0]["local_time"].endswith("T19:00")
    assert body["suggestions"][0]["weekday"] == 3


def test_other_projects_posts_do_not_leak_into_the_matrix(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    other_id = _project(api_client)
    _seed(tmp_path / "api.db", other_id, _history())

    response = api_client.get(f"/api/v1/projects/{project_id}/strategy/posting-times")

    body = response.json()
    assert body["sample_size"] == 0
    assert all(cell is None for row in body["matrix"] for cell in row)


def test_heatmap_does_not_mix_shorts_with_long_videos(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    db_file = tmp_path / "api.db"
    _seed(db_file, project_id, _history(), fmt="short")
    url = f"/api/v1/projects/{project_id}/strategy/posting-times"

    long_body = api_client.get(url).json()  # padrão: longos
    short_body = api_client.get(url, params={"format": "short"}).json()

    assert long_body["sample_size"] == 0
    assert short_body["sample_size"] == 8
    assert api_client.get(url, params={"format": "reels"}).status_code == 422


def test_one_production_in_two_accounts_weighs_once_in_the_matrix(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    _seed_two_accounts(tmp_path / "api.db", project_id, _local(2026, 10, 8, 19), 100)

    body = api_client.get(f"/api/v1/projects/{project_id}/strategy/posting-times").json()

    assert body["sample_size"] == 1
    assert body["counts"][3][19] == 1
    assert body["mean_views"][3][19] == 200  # média de 100 e 300, não duas amostras
