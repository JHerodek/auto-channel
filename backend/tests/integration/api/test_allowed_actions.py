"""A produção informa à UI quais ações estão disponíveis no estado atual (F1-T26a)."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.api.test_compliance import _project, _seed_review


def test_review_offers_export_schedule_and_archive_only(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)

    body = api_client.get(f"/api/v1/projects/{project_id}/productions/{production_id}").json()

    assert body["status"] == "REVIEW"
    assert set(body["allowed_actions"]) == {"schedule", "export", "archive"}
