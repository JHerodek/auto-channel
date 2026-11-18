import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.orm import sessionmaker

from autochannel.db.models.production import Production


def _project(client: TestClient) -> str:
    response = client.post("/api/v1/projects", json={"name": "Canal Sono"})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _insert_production(tmp_path: Path, project_id: str, status: str = "IDEA") -> str:
    """Não há rota de criação ainda (nasce ao aprovar uma ideia, F1-T05): insere direto."""
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    production_id = uuid.uuid4()
    with sessionmaker(engine)() as session, session.begin():
        session.add(
            Production(
                id=production_id,
                project_id=uuid.UUID(project_id),
                working_title="Sono",
                status=status,
                formats=["long_16x9"],
            )
        )
    engine.dispose()
    return str(production_id)


def test_delete_active_production_is_409(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _insert_production(tmp_path, project_id)
    response = api_client.delete(f"/api/v1/projects/{project_id}/productions/{production_id}")
    assert response.status_code == 409
    assert response.json()["code"] == "production.not_archived"


def test_archive_then_delete_removes_it(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _insert_production(tmp_path, project_id)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}"

    archived = api_client.post(f"{base}/actions/archive")
    assert archived.status_code == 200, archived.text
    assert archived.json()["status"] == "ARCHIVED"

    assert api_client.delete(base).status_code == 204
    assert api_client.get(base).status_code == 404


def test_approve_idea_moves_status(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _insert_production(tmp_path, project_id)
    response = api_client.post(
        f"/api/v1/projects/{project_id}/productions/{production_id}/actions/approve-idea"
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "IDEA_APPROVED"


def test_invalid_action_is_409(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _insert_production(tmp_path, project_id)
    response = api_client.post(
        f"/api/v1/projects/{project_id}/productions/{production_id}/actions/export"
    )
    assert response.status_code == 409


def test_series_crud(api_client: TestClient) -> None:
    project_id = _project(api_client)
    created = api_client.post(
        f"/api/v1/projects/{project_id}/series", json={"name": "Rotina noturna"}
    )
    assert created.status_code == 201, created.text
    listed = api_client.get(f"/api/v1/projects/{project_id}/series")
    assert [item["name"] for item in listed.json()] == ["Rotina noturna"]
