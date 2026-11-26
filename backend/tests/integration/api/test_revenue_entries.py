"""Lançamentos manuais de receita (F4-T12, passo 2): API com banco real, sem rede."""

import asyncio
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from autochannel.db.engine import create_engine
from autochannel.db.models.audit_log import AuditLog
from autochannel.db.models.revenue_entry import RevenueEntry
from tests.integration.api.test_monetization import LINK
from tests.integration.api.test_revenue_imports import _seed_publication_in

DAY = "2026-11-05"
BASE = "/api/v1/projects/{project_id}/revenue/entries"


def _project(client: TestClient, name: str) -> str:
    response = client.post("/api/v1/projects", json={"name": name})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _link(client: TestClient, project_id: str) -> str:
    response = client.post(f"/api/v1/projects/{project_id}/monetization/links", json=LINK)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _entry(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "stream": "affiliate",
        "occurred_on": DAY,
        "amount": "250.00",
        "currency": "BRL",
        "fx_rate": "5.00",
        "note": "Hotmart, 5 vendas",
    }
    body.update(overrides)
    return body


def _run_db(db_file: Path, work: Any) -> Any:
    async def run() -> Any:
        engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with factory() as session:
                return await work(session)
        finally:
            await engine.dispose()

    return asyncio.run(run())


def _post(client: TestClient, project_id: str, body: dict[str, Any]) -> Any:
    return client.post(BASE.format(project_id=project_id), json=body)


def test_brl_entry_with_rate_is_manual_and_converted(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Receita Manual")
    response = _post(api_client, project_id, _entry())
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["source"] == "manual"
    assert body["is_estimated"] is False
    assert body["amount"] == "250.0000"
    assert body["amount_usd"] == "50.0000"
    assert body["fx_rate"] == "5.0000"
    assert body["stream"] == "affiliate"


def test_usd_entry_needs_no_rate(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Receita Usd")
    response = _post(api_client, project_id, _entry(currency="USD", fx_rate=None, amount="12.5"))
    assert response.status_code == 201, response.text
    assert response.json()["amount_usd"] == "12.5000"
    assert response.json()["fx_rate"] is None


def test_foreign_currency_without_rate_is_422(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Sem Taxa")
    response = _post(api_client, project_id, _entry(currency="EUR", fx_rate=None))
    assert response.status_code == 422
    assert response.json()["code"] == "fx.rate_required"


def test_other_stream_is_rejected_with_clear_message(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Fluxo Outros")
    response = _post(api_client, project_id, _entry(stream="other"))
    assert response.status_code == 422
    assert "calculado pelo YouTube" in response.text


def test_zero_amount_and_future_date_are_422(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Validacao")
    assert _post(api_client, project_id, _entry(amount="0")).status_code == 422
    future = (datetime.now(UTC).date() + timedelta(days=30)).isoformat()
    response = _post(api_client, project_id, _entry(occurred_on=future))
    assert response.status_code == 422
    assert response.json()["code"] == "revenue.date_in_future"


def test_link_from_other_project_is_404(api_client: TestClient) -> None:
    owner = _project(api_client, "Canal Dono do Link")
    other = _project(api_client, "Canal Intruso")
    link_id = _link(api_client, owner)
    response = _post(api_client, other, _entry(monetization_link_id=link_id))
    assert response.status_code == 404
    assert response.json()["code"] == "revenue.link_not_found"


def test_publication_from_other_project_is_404(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client, "Canal Sem Video")
    _other_project, publication_id = _seed_publication_in(
        tmp_path / "api.db", datetime(2026, 12, 1, tzinfo=UTC)
    )
    response = _post(api_client, project_id, _entry(publication_id=str(publication_id)))
    assert response.status_code == 404
    assert response.json()["code"] == "revenue.publication_not_found"


def test_second_manual_entry_same_stream_and_day_is_409(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Duplicado")
    assert _post(api_client, project_id, _entry()).status_code == 201
    response = _post(api_client, project_id, _entry(amount="10.00"))
    assert response.status_code == 409
    assert response.json()["detail"] == "já existe lançamento deste fluxo neste dia; edite-o"


def test_other_stream_same_day_is_allowed(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Dois Fluxos")
    assert _post(api_client, project_id, _entry()).status_code == 201
    response = _post(api_client, project_id, _entry(stream="sponsorship", amount="100"))
    assert response.status_code == 201, response.text


def test_patch_recalculates_usd_and_clears_rate_on_usd(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Edicao")
    created = _post(api_client, project_id, _entry()).json()
    url = BASE.format(project_id=project_id) + f"/{created['id']}"
    patched = api_client.patch(url, json={"amount": "500.00"})
    assert patched.status_code == 200, patched.text
    assert patched.json()["amount_usd"] == "100.0000"
    to_usd = api_client.patch(url, json={"currency": "USD", "fx_rate": None, "amount": "20"})
    assert to_usd.status_code == 200, to_usd.text
    assert to_usd.json()["amount_usd"] == "20.0000"
    assert to_usd.json()["fx_rate"] is None


def test_studio_entry_is_not_editable_or_deletable(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client, "Canal Importado")
    project_uuid = uuid.UUID(project_id)
    now = datetime(2026, 12, 1, tzinfo=UTC)

    async def seed(session: Any) -> uuid.UUID:
        row = RevenueEntry(
            project_id=project_uuid,
            source="studio_csv",
            stream="ads",
            occurred_on=date(2026, 11, 5),
            amount=1.23,
            currency="USD",
            amount_usd=1.23,
            is_estimated=True,
            note="",
            imported_at=now,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
        await session.commit()
        return row.id

    studio_id = _run_db(tmp_path / "api.db", seed)
    url = BASE.format(project_id=project_id) + f"/{studio_id}"
    assert api_client.patch(url, json={"note": "x"}).status_code == 409
    assert api_client.delete(url).status_code == 409


def test_delete_manual_entry_and_audit_trail(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client, "Canal Apagar")
    created = _post(api_client, project_id, _entry()).json()
    url = BASE.format(project_id=project_id) + f"/{created['id']}"
    assert api_client.delete(url).status_code == 204
    assert api_client.delete(url).status_code == 404
    listed = api_client.get(BASE.format(project_id=project_id)).json()
    assert listed == {"items": [], "next_cursor": None}

    async def actions(session: Any) -> list[str]:
        rows = await session.scalars(
            select(AuditLog.action).where(AuditLog.entity == "revenue_entries")
        )
        return sorted(rows.all())

    assert _run_db(tmp_path / "api.db", actions) == ["revenue.entry_create", "revenue.entry_delete"]


def test_entries_are_paginated_by_cursor(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Paginado")
    for offset in range(5):
        day = f"2026-11-0{offset + 1}"
        assert _post(api_client, project_id, _entry(occurred_on=day)).status_code == 201
    url = BASE.format(project_id=project_id)

    first = api_client.get(url, params={"limit": 2}).json()
    second = api_client.get(url, params={"limit": 2, "cursor": first["next_cursor"]}).json()
    third = api_client.get(url, params={"limit": 2, "cursor": second["next_cursor"]}).json()

    days = [item["occurred_on"] for page in (first, second, third) for item in page["items"]]
    assert days == [f"2026-11-0{n}" for n in (5, 4, 3, 2, 1)]
    assert third["next_cursor"] is None
    assert api_client.get(url, params={"limit": 201}).status_code == 422
    assert api_client.get(url, params={"cursor": "lixo"}).status_code == 400
