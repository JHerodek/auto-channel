import asyncio
import uuid
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.ext.asyncio import async_sessionmaker

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings
from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.usage.service import record_usage
from tests.conftest import LOCAL_BASE_URL


@pytest.fixture
def usage_client(
    tmp_path: Path, local_security: SecuritySettings
) -> Iterator[tuple[TestClient, Path]]:
    db_file = tmp_path / "usage-api.db"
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


def _project(client: TestClient) -> str:
    response = client.post("/api/v1/projects", json={"name": "Canal Custo"})
    assert response.status_code == 201
    project_id: str = response.json()["id"]
    return project_id


def test_budgets_start_empty_and_upsert_by_provider(usage_client: tuple[TestClient, Path]) -> None:
    client, _ = usage_client
    base = f"/api/v1/projects/{_project(client)}/budgets"

    assert client.get(base).json() == []
    client.put(base, json=[{"provider": "veo", "limit_usd": "5.00"}])
    again = client.put(base, json=[{"provider": "veo", "limit_usd": "8.00"}])

    assert again.status_code == 200
    budgets = again.json()
    assert len(budgets) == 1
    assert budgets[0]["provider"] == "veo"
    assert budgets[0]["limit_usd"] == 8.0
    assert budgets[0]["on_exceed"] == "block_paid"


def test_budget_rejects_non_positive_limit(usage_client: tuple[TestClient, Path]) -> None:
    client, _ = usage_client

    response = client.put(f"/api/v1/projects/{_project(client)}/budgets", json=[{"limit_usd": "0"}])

    assert response.status_code == 422


def test_usage_summary_reports_spent_and_percentage(
    usage_client: tuple[TestClient, Path],
) -> None:
    client, db_file = usage_client
    project_id = _project(client)
    client.put(
        f"/api/v1/projects/{project_id}/budgets",
        json=[{"provider": "veo", "limit_usd": "5.00"}],
    )
    asyncio.run(_seed(db_file, project_id))

    body = client.get(
        f"/api/v1/projects/{project_id}/usage/summary", params={"month": "2026-11"}
    ).json()

    assert body["month"] == "2026-11"
    assert body["total_spent_usd"] == 4.1
    assert body["by_provider"] == [
        {"provider": "veo", "spent_usd": 4.1, "limit_usd": 5.0, "pct_used": 82.0}
    ]


async def _seed(db_file: Path, project_id: str) -> None:
    engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            for cost in ("1.00", "2.50", "0.60"):
                await record_usage(
                    session,
                    project_id=uuid.UUID(project_id),
                    provider="veo",
                    metric="api_calls",
                    quantity=Decimal("1"),
                    cost_usd=Decimal(cost),
                    job_id=None,
                    occurred_on=date(2026, 11, 3),
                )
            await session.commit()
    finally:
        await engine.dispose()
