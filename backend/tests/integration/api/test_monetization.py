"""API de monetização (F4-T07): links com aviso, estágio e isolamento por projeto, banco real."""

import asyncio
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from autochannel.db.engine import create_engine
from autochannel.db.models.strategy_report import StrategyReport

AVISO = "Contém links de afiliado: posso ganhar uma comissão sem custo extra para você."
LINK = {
    "name": "Livro de sono",
    "url": "https://exemplo.com/livro",
    "network": "amazon",
    "tags": ["sono"],
    "disclosure_text": AVISO,
}


def _project(client: TestClient, name: str) -> str:
    response = client.post("/api/v1/projects", json={"name": name})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _seed_report(db_file: Path, project_id: str, content: dict[str, Any]) -> None:
    async def run() -> None:
        engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            session.add(
                StrategyReport(
                    project_id=uuid.UUID(project_id),
                    kind="monetization",
                    period="2026-11-24",
                    content=content,
                    model="",
                    applied=False,
                )
            )
            await session.commit()
        await engine.dispose()

    asyncio.run(run())


def test_link_without_disclosure_is_422(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Afiliado Sem Aviso")
    body = {**LINK, "disclosure_text": "   "}
    response = api_client.post(f"/api/v1/projects/{project_id}/monetization/links", json=body)
    assert response.status_code == 422


def test_link_with_non_http_url_is_422(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Afiliado Url")
    body = {**LINK, "url": "javascript:alert(1)"}
    response = api_client.post(f"/api/v1/projects/{project_id}/monetization/links", json=body)
    assert response.status_code == 422


def test_create_and_list_link(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Afiliado Lista")
    created = api_client.post(f"/api/v1/projects/{project_id}/monetization/links", json=LINK)
    assert created.status_code == 201, created.text
    links = api_client.get(f"/api/v1/projects/{project_id}/monetization/links").json()
    assert [link["name"] for link in links] == ["Livro de sono"]
    assert links[0]["disclosure_text"] == AVISO


def test_overview_without_report_asks_for_collection(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Sem Dados")
    body = api_client.get(f"/api/v1/projects/{project_id}/monetization").json()
    assert body["progress"] is None
    assert "Sem dados" in body["plan"]
    assert body["thresholds"]["verified_on"] == "2026-11-24"
    assert body["thresholds"]["verification_status"].startswith("pendente")
    assert "estimativa" in body["estimate_notice"]


def test_overview_computes_stage_from_last_report(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client, "Canal Estagio")
    _seed_report(
        tmp_path / "api.db",
        project_id,
        {
            "subscribers": 640,
            "watch_hours_12m": 1900.0,
            "subs_growth_28d": 40,
            "hours_growth_28d": 150.0,
            "shorts_views_90d": None,
            "collected_on": "2026-11-24",
        },
    )
    body = api_client.get(f"/api/v1/projects/{project_id}/monetization").json()
    assert body["progress"]["pct_subscribers"] == 64.0
    assert body["progress"]["pct_hours"] == 47.5
    assert body["progress"]["pct_shorts"] is None
    assert body["progress"]["eta_days"] == 392
    assert body["progress"]["eligible_long"] is False


def test_links_and_stage_are_isolated_per_project(api_client: TestClient, tmp_path: Path) -> None:
    mine = _project(api_client, "Canal Isolado A")
    other = _project(api_client, "Canal Isolado B")
    created = api_client.post(f"/api/v1/projects/{other}/monetization/links", json=LINK).json()
    _seed_report(tmp_path / "api.db", other, {"subscribers": 5000, "watch_hours_12m": 9000.0})

    assert api_client.get(f"/api/v1/projects/{mine}/monetization/links").json() == []
    mine_view = api_client.get(f"/api/v1/projects/{mine}/monetization").json()
    assert mine_view["progress"] is None
    patched = api_client.patch(
        f"/api/v1/projects/{mine}/monetization/links/{created['id']}", json={"name": "X"}
    )
    assert patched.status_code == 404
    deleted = api_client.delete(f"/api/v1/projects/{mine}/monetization/links/{created['id']}")
    assert deleted.status_code == 404


def test_patch_can_disable_a_link_and_delete_removes_it(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Afiliado Editar")
    created = api_client.post(f"/api/v1/projects/{project_id}/monetization/links", json=LINK).json()
    url = f"/api/v1/projects/{project_id}/monetization/links/{created['id']}"
    disabled = api_client.patch(url, json={"is_active": False})
    assert disabled.status_code == 200
    assert disabled.json()["is_active"] is False
    assert api_client.delete(url).status_code == 204
    assert api_client.get(f"/api/v1/projects/{project_id}/monetization/links").json() == []


def test_collect_action_is_accepted(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Coleta")
    response = api_client.post(f"/api/v1/projects/{project_id}/monetization/actions/collect")
    assert response.status_code == 202
    assert "job_id" in response.json()


def test_collect_action_uses_the_shared_analytics_rate_key(
    api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cota do YouTube Analytics é contada uma vez: a coleta manual usa a mesma chave."""
    from types import SimpleNamespace

    from autochannel.api.monetization import router as monetization_router
    from autochannel.publishers.youtube.analytics import YOUTUBE_ANALYTICS_RATE_KEY

    captured: dict[str, Any] = {}

    async def fake_enqueue(*args: Any, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return SimpleNamespace(id=uuid.uuid4())

    monkeypatch.setattr(monetization_router, "enqueue", fake_enqueue)
    project_id = _project(api_client, "Canal Cota Única")
    response = api_client.post(f"/api/v1/projects/{project_id}/monetization/actions/collect")
    assert response.status_code == 202
    assert captured["rate_key"] == YOUTUBE_ANALYTICS_RATE_KEY
