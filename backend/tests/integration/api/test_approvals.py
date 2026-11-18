"""Leitura do histórico de aprovações (F1-T26a)."""

import uuid
from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.api.test_compliance import _project, _seed_review


def test_history_is_empty_before_any_approval(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)

    response = api_client.get(
        f"/api/v1/projects/{project_id}/productions/{production_id}/approvals"
    )

    assert response.status_code == 200
    assert response.json() == []


def test_unknown_production_is_not_found(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)

    response = api_client.get(f"/api/v1/projects/{project_id}/productions/{uuid.uuid4()}/approvals")

    assert response.status_code == 404
