"""Painel de receita, leitura (F4-T13, passo 2): API com banco real, sem rede.

Cenário de 3 fontes no mês de novembro/2026:
- dia 5: `youtube_api` (ads 0,90 e other 0,30) e `studio_csv` (ads 1,10): vale o CSV, 1,10 total;
- dia 6: lançamento manual de afiliado, 250 BRL com taxa 5 = 50 USD, no vídeo publicado;
- custo de uso: 10,00 (dia 5) e 2,00 (dia 6) = 12,00.
"""

import asyncio
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.db.engine import create_engine
from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.revenue_entry import RevenueEntry
from autochannel.db.models.strategy_report import StrategyReport
from autochannel.db.models.usage_record import UsageRecord
from tests.integration.api.test_revenue_imports import _seed_publication_in

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
SUMMARY = "/api/v1/projects/{project_id}/revenue/summary"
SERIES = "/api/v1/projects/{project_id}/revenue/series"
MONTHLY = "/api/v1/projects/{project_id}/revenue/monthly"
BY_VIDEO = "/api/v1/projects/{project_id}/revenue/by-video"
NOV = {"from": "2026-11-01", "to": "2026-11-30"}


def _run_db(db_file: Path, work: Any) -> Any:
    async def run() -> Any:
        engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with factory() as session:
                await work(session)
                await session.commit()
        finally:
            await engine.dispose()

    return asyncio.run(run())


def _entry(
    project_id: uuid.UUID,
    source: str,
    stream: str,
    day: date,
    amount: str,
    *,
    publication_id: uuid.UUID | None = None,
    is_estimated: bool = True,
) -> RevenueEntry:
    value = Decimal(amount)
    return RevenueEntry(
        project_id=project_id,
        source=source,
        stream=stream,
        occurred_on=day,
        publication_id=publication_id,
        amount=value,
        currency="USD",
        amount_usd=value,
        is_estimated=is_estimated,
        note="",
        imported_at=NOW,
        created_at=NOW,
        updated_at=NOW,
    )


def _seed_scenario(db_file: Path, project_id: uuid.UUID, publication_id: uuid.UUID) -> None:
    async def work(session: AsyncSession) -> None:
        session.add_all(
            [
                _entry(project_id, "youtube_api", "ads", date(2026, 11, 5), "0.90"),
                _entry(project_id, "youtube_api", "other", date(2026, 11, 5), "0.30"),
                _entry(project_id, "studio_csv", "ads", date(2026, 11, 5), "1.10"),
                RevenueEntry(
                    project_id=project_id,
                    source="manual",
                    stream="affiliate",
                    occurred_on=date(2026, 11, 6),
                    publication_id=publication_id,
                    amount=Decimal("250.0000"),
                    currency="BRL",
                    amount_usd=Decimal("50.0000"),
                    fx_rate=Decimal("5.0000"),
                    is_estimated=False,
                    note="",
                    imported_at=NOW,
                    created_at=NOW,
                    updated_at=NOW,
                ),
                UsageRecord(
                    project_id=project_id,
                    provider="gemini",
                    metric="tokens",
                    quantity=Decimal("1"),
                    cost_usd=Decimal("10.0000"),
                    occurred_on=date(2026, 11, 5),
                ),
                UsageRecord(
                    project_id=project_id,
                    provider="gemini",
                    metric="tokens",
                    quantity=Decimal("1"),
                    cost_usd=Decimal("2.0000"),
                    occurred_on=date(2026, 11, 6),
                ),
                AnalyticsSnapshot(
                    project_id=project_id,
                    publication_id=publication_id,
                    captured_at=NOW,
                    window="d28",
                    views=2000,
                ),
            ]
        )

    _run_db(db_file, work)


def _seeded(client: TestClient, tmp_path: Path) -> tuple[str, uuid.UUID]:
    project_id, publication_id = _seed_publication_in(
        tmp_path / "api.db", datetime(2026, 11, 10, tzinfo=UTC)
    )
    _seed_scenario(tmp_path / "api.db", project_id, publication_id)
    return str(project_id), publication_id


def test_summary_combines_the_three_sources_and_the_cost(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id, _ = _seeded(api_client, tmp_path)
    response = api_client.get(SUMMARY.format(project_id=project_id), params=NOV)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["revenue_usd"] == "51.10"
    assert body["estimated_usd"] == "1.10"
    assert body["estimated_share_pct"] == "2.2"
    assert body["cost_usd"] == "12.00"
    assert body["margin_usd"] == "39.10"
    assert body["margin_pct"] == "76.5"
    assert body["rpm"] == "25.55"
    assert body["views"] == 2000
    assert body["videos_published"] == 1
    assert body["revenue_per_video_usd"] == "51.10"
    assert body["cpm_avg"] is None
    assert body["monetized"] is True
    assert body["unconverted_count"] == 0


def test_series_by_source_uses_the_effective_entries(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id, _ = _seeded(api_client, tmp_path)
    response = api_client.get(SERIES.format(project_id=project_id), params=NOV)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["group"] == "source"
    assert body["keys"] == ["manual", "studio_csv"]
    assert body["days"] == [
        {"day": "2026-11-05", "total_usd": "1.10", "values": {"studio_csv": "1.10"}},
        {"day": "2026-11-06", "total_usd": "50.00", "values": {"manual": "50.00"}},
    ]


def test_series_by_stream_groups_by_flow(api_client: TestClient, tmp_path: Path) -> None:
    project_id, _ = _seeded(api_client, tmp_path)
    response = api_client.get(
        SERIES.format(project_id=project_id), params={**NOV, "group": "stream"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["keys"] == ["ads", "affiliate"]


def test_monthly_puts_cost_and_margin_next_to_revenue(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id, _ = _seeded(api_client, tmp_path)
    response = api_client.get(MONTHLY.format(project_id=project_id), params=NOV)
    assert response.status_code == 200, response.text
    assert response.json()["months"] == [
        {
            "month": "2026-11",
            "revenue_usd": "51.10",
            "cost_usd": "12.00",
            "margin_usd": "39.10",
        }
    ]


def test_by_video_separates_the_channel_from_each_video(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id, _ = _seeded(api_client, tmp_path)
    response = api_client.get(BY_VIDEO.format(project_id=project_id), params=NOV)
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    video, channel = items
    assert video["revenue_usd"] == "50.00"
    assert video["views"] == 2000
    assert video["rpm"] == "25.00"
    assert video["label"] not in ("", "Canal (sem vídeo)")
    assert channel == {
        "publication_id": None,
        "label": "Canal (sem vídeo)",
        "revenue_usd": "1.10",
        "views": 0,
        "rpm": None,
    }


def test_not_monetized_state_comes_from_the_last_collection(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id, _ = _seeded(api_client, tmp_path)

    async def work(session: AsyncSession) -> None:
        session.add(
            StrategyReport(
                project_id=uuid.UUID(project_id),
                kind="monetization",
                period="2026-11-30",
                content={"monetized": False},
                model="",
                applied=False,
            )
        )

    _run_db(tmp_path / "api.db", work)
    body = api_client.get(SUMMARY.format(project_id=project_id), params=NOV).json()
    assert body["monetized"] is False


def test_summary_is_isolated_per_project(api_client: TestClient, tmp_path: Path) -> None:
    project_id, _ = _seeded(api_client, tmp_path)
    other = api_client.post("/api/v1/projects", json={"name": "Outro canal"}).json()["id"]
    response = api_client.get(SUMMARY.format(project_id=other), params=NOV)
    assert response.status_code == 200, response.text
    assert response.json()["revenue_usd"] == "0.00"
    again = api_client.get(SUMMARY.format(project_id=project_id), params=NOV).json()
    assert again["revenue_usd"] == "51.10"


def test_inverted_range_is_422(api_client: TestClient, tmp_path: Path) -> None:
    project_id, _ = _seeded(api_client, tmp_path)
    response = api_client.get(
        SUMMARY.format(project_id=project_id), params={"from": "2026-11-30", "to": "2026-11-01"}
    )
    assert response.status_code == 422
    assert response.json()["code"] == "revenue.bad_range"


def test_range_longer_than_a_year_is_422(api_client: TestClient, tmp_path: Path) -> None:
    project_id, _ = _seeded(api_client, tmp_path)
    response = api_client.get(
        SERIES.format(project_id=project_id),
        params={"from": "2024-01-01", "to": "2026-11-30"},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "revenue.range_too_long"


def test_default_period_follows_the_project_timezone(
    api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """01:00 UTC de 29/12: em America/Sao_Paulo (padrão do projeto) ainda é dia 28."""
    monkeypatch.setattr(
        "autochannel.api.revenue.dashboard.utcnow",
        lambda: datetime(2026, 12, 29, 1, 0, tzinfo=UTC),
    )
    project_id = api_client.post("/api/v1/projects", json={"name": "Canal Fuso"}).json()["id"]

    body = api_client.get(SUMMARY.format(project_id=project_id)).json()

    assert body["end"] == "2026-12-28"
    assert body["start"] == "2026-12-01"
