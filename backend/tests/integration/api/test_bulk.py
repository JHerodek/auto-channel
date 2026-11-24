"""Ações em massa do Kanban (F3-T05, passo 4) e tabela de transições (passo 1)."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.api.test_compliance import _project
from tests.integration.api.test_productions import _insert_production


def test_bulk_approve_reports_each_item(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    ok_a = _insert_production(tmp_path, project_id, status="IDEA")
    ok_b = _insert_production(tmp_path, project_id, status="IDEA")
    bad = _insert_production(tmp_path, project_id, status="SCRIPT_REVIEW")

    response = api_client.post(
        f"/api/v1/projects/{project_id}/productions/actions/bulk",
        json={"ids": [ok_a, bad, ok_b], "event": "approve_idea"},
    )

    assert response.status_code == 200, response.text
    results = {item["id"]: item for item in response.json()["results"]}
    assert results[ok_a]["ok"] is True
    assert results[ok_b]["ok"] is True
    assert results[bad]["ok"] is False
    assert results[bad]["error"] == "production.invalid_transition"


def test_bulk_refuses_an_event_that_is_not_public(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _insert_production(tmp_path, project_id, status="IDEA")

    response = api_client.post(
        f"/api/v1/projects/{project_id}/productions/actions/bulk",
        json={"ids": [production_id], "event": "fail"},
    )

    assert response.status_code == 422


def test_transition_table_is_exposed(api_client: TestClient) -> None:
    body = api_client.get("/api/v1/production-transitions").json()

    approve = next(item for item in body if item["event"] == "approve_idea")
    assert approve == {"event": "approve_idea", "from": ["IDEA"], "to": "IDEA_APPROVED"}
