import asyncio
import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.ext.asyncio import async_sessionmaker

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings
from autochannel.db.base import Base, utcnow
from autochannel.db.engine import create_engine
from autochannel.db.models.revenue_entry import RevenueEntry
from autochannel.db.models.social_account import SocialAccount
from autochannel.jobs.registry import today_in
from autochannel.usage.service import record_usage
from tests.conftest import LOCAL_BASE_URL


@pytest.fixture
def overview_client(
    tmp_path: Path, local_security: SecuritySettings
) -> Iterator[tuple[TestClient, Path]]:
    db_file = tmp_path / "overview-api.db"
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


def _project(client: TestClient, name: str) -> str:
    response = client.post("/api/v1/projects", json={"name": name})
    assert response.status_code == 201
    project_id: str = response.json()["id"]
    return project_id


def _card(body: dict[str, object], project_id: str) -> dict[str, object]:
    cards = body["projects"]
    assert isinstance(cards, list)
    for card in cards:
        assert isinstance(card, dict)
        project = card["project"]
        assert isinstance(project, dict)
        if project["id"] == project_id:
            return card
    raise AssertionError(f"projeto {project_id} ausente da visão geral")


async def _seed(db_file: Path, project_id: str, *, spend: str, revoke: bool) -> None:
    engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    factory = async_sessionmaker(engine, expire_on_commit=False)
    pid = uuid.UUID(project_id)
    try:
        async with factory() as session:
            await record_usage(
                session,
                project_id=pid,
                provider="gemini",
                metric="api_calls",
                quantity=Decimal("1"),
                cost_usd=Decimal(spend),
                job_id=None,
                occurred_on=utcnow().date(),
            )
            if revoke:
                now = datetime.now(UTC)
                session.add(
                    SocialAccount(
                        id=uuid.uuid4(),
                        project_id=pid,
                        platform="youtube",
                        external_account_id="UC-revogado",
                        status="revoked",
                        connected_at=now,
                        extra={},
                        created_at=now,
                        updated_at=now,
                    )
                )
            await session.commit()
    finally:
        await engine.dispose()


def test_overview_is_empty_for_a_new_installation(overview_client: tuple[TestClient, Path]) -> None:
    client, _ = overview_client

    body = client.get("/api/v1/overview").json()

    assert body["projects"] == []
    assert body["alerts"] == []
    assert body["quota"]["youtube_used"] == 0
    assert body["quota"]["youtube_limit"] == 10_000
    assert body["disk"]["state"] == "ok"


def test_budget_at_85_percent_raises_budget_alert(overview_client: tuple[TestClient, Path]) -> None:
    client, db_file = overview_client
    project_id = _project(client, "Canal Teto")
    budget = client.put(
        f"/api/v1/projects/{project_id}/budgets",
        json=[{"limit_usd": "10.00", "alert_pct": 80}],
    )
    assert budget.status_code == 200
    asyncio.run(_seed(db_file, project_id, spend="8.50", revoke=False))

    body = client.get("/api/v1/overview").json()

    card = _card(body, project_id)
    assert card["spent_month_usd"] == "8.5000"
    assert card["budget_pct"] == 85.0
    alerts = [a for a in body["alerts"] if a["kind"] == "budget_alert"]
    assert len(alerts) == 1
    assert alerts[0]["project_id"] == project_id
    assert alerts[0]["pct"] == 85.0


def test_revoked_account_raises_token_revoked(overview_client: tuple[TestClient, Path]) -> None:
    client, db_file = overview_client
    project_id = _project(client, "Canal Revogado")
    asyncio.run(_seed(db_file, project_id, spend="0.10", revoke=True))

    body = client.get("/api/v1/overview").json()

    alerts = [a for a in body["alerts"] if a["kind"] == "token_revoked"]
    assert len(alerts) == 1
    assert alerts[0]["project_id"] == project_id
    assert alerts[0]["platform"] == "youtube"


def test_card_without_budget_has_null_budget_pct(overview_client: tuple[TestClient, Path]) -> None:
    client, _ = overview_client
    project_id = _project(client, "Canal Sem Teto")

    card = _card(client.get("/api/v1/overview").json(), project_id)

    assert card["budget_pct"] is None
    assert card["pending_approvals"] == 0
    assert card["views_28d"] == 0
    assert card["productions_by_status"] == {}


async def _seed_dead_job(db_file: Path, project_id: str) -> None:
    from autochannel.db.models.job import Job

    engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    factory = async_sessionmaker(engine, expire_on_commit=False)
    now = datetime.now(UTC)
    try:
        async with factory() as session:
            session.add(
                Job(
                    id=uuid.uuid4(),
                    project_id=uuid.UUID(project_id),
                    type="render.segment",
                    payload={},
                    status="dead",
                    run_after=now,
                    created_at=now,
                    updated_at=now,
                )
            )
            await session.commit()
    finally:
        await engine.dispose()


def test_dead_job_raises_job_dead_with_project_slug(
    overview_client: tuple[TestClient, Path],
) -> None:
    client, db_file = overview_client
    project_id = _project(client, "Canal Fila")
    asyncio.run(_seed_dead_job(db_file, project_id))

    body = client.get("/api/v1/overview").json()

    alerts = [a for a in body["alerts"] if a["kind"] == "job_dead"]
    assert len(alerts) == 1
    assert alerts[0]["count"] == 1
    assert alerts[0]["project_slug"] == "canal-fila"


async def _seed_revenue(db_file: Path, project_id: str, amount: str, day: date) -> None:
    engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    factory = async_sessionmaker(engine, expire_on_commit=False)
    now = utcnow()
    try:
        async with factory() as session:
            value = Decimal(amount)
            session.add(
                RevenueEntry(
                    project_id=uuid.UUID(project_id),
                    source="manual",
                    stream="affiliate",
                    occurred_on=day,
                    amount=value,
                    currency="USD",
                    amount_usd=value,
                    is_estimated=False,
                    note="",
                    imported_at=now,
                    created_at=now,
                    updated_at=now,
                )
            )
            await session.commit()
    finally:
        await engine.dispose()


def test_overview_sums_the_month_revenue_of_all_projects(
    overview_client: tuple[TestClient, Path],
) -> None:
    client, db_file = overview_client
    first = _project(client, "Canal Receita A")
    second = _project(client, "Canal Receita B")
    day = today_in("America/Sao_Paulo", utcnow())
    asyncio.run(_seed_revenue(db_file, first, "10.00", day))
    asyncio.run(_seed_revenue(db_file, second, "5.50", day))
    asyncio.run(_seed(db_file, first, spend="2.00", revoke=False))

    body = client.get("/api/v1/overview").json()

    assert body["revenue_month"] == {
        "revenue_usd": "15.50",
        "cost_usd": "2.00",
        "margin_usd": "13.50",
        "margin_pct": "87.1",
    }
    assert _card(body, first)["revenue_month_usd"] == "10.00"
    assert _card(body, second)["revenue_month_usd"] == "5.50"
