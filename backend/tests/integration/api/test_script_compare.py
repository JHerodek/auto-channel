"""Comparação entre versões do roteiro (F3-T04, passo 2): diff cena a cena pela API."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.api.test_compliance import _project
from tests.integration.api.test_script_restore import _seed_two_versions


def test_compare_marks_each_scene_of_v1_against_v2(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id, _ = _seed_two_versions(tmp_path, project_id)
    url = f"/api/v1/projects/{project_id}/productions/{production_id}/scripts/compare"

    body = api_client.get(url, params={"a": 1, "b": 2}).json()

    assert [item["status"] for item in body] == ["edited", "edited", "edited"]
    first = body[0]
    assert first["before_position"] == 0
    assert first["after_position"] == 0
    assert first["words"] == [
        {"op": "equal", "text": "Narração"},
        {"op": "delete", "text": "1.0"},
        {"op": "insert", "text": "2.0"},
        {"op": "equal", "text": "sobre o sono."},
    ]


def test_compare_with_an_unknown_version_is_404(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id, _ = _seed_two_versions(tmp_path, project_id)
    url = f"/api/v1/projects/{project_id}/productions/{production_id}/scripts/compare"

    response = api_client.get(url, params={"a": 1, "b": 9})

    assert response.status_code == 404
    assert response.json()["code"] == "script.version_not_found"
