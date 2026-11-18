from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from autochannel.db.models.job import Job
from autochannel.db.models.production import Production


def _project(client: TestClient) -> str:
    response = client.post("/api/v1/projects", json={"name": "Canal Sono"})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _manual_idea(client: TestClient, project_id: str, title: str) -> str:
    response = client.post(
        f"/api/v1/projects/{project_id}/ideas",
        json={"title": title, "angle": "ângulo", "keywords": ["sono"]},
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _count(tmp_path: Path, model: type) -> int:
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session:
        total = session.scalar(select(func.count()).select_from(model))
    engine.dispose()
    return int(total or 0)


def test_generate_answers_202_with_job(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    response = api_client.post(
        f"/api/v1/projects/{project_id}/ideas/actions/generate", json={"count": 3}
    )
    assert response.status_code == 202, response.text
    assert "job_id" in response.json()
    assert _count(tmp_path, Job) == 1


def test_approve_creates_one_production_and_one_script_job(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    idea_id = _manual_idea(api_client, project_id, "5 hábitos para dormir melhor")

    response = api_client.post(f"/api/v1/projects/{project_id}/ideas/{idea_id}/actions/approve")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "approved"

    assert _count(tmp_path, Production) == 1
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session:
        production = session.execute(select(Production)).scalar_one()
        script_jobs = session.scalar(
            select(func.count()).select_from(Job).where(Job.type == "script.generate")
        )
    engine.dispose()
    assert production.status == "IDEA_APPROVED"
    assert script_jobs == 1


def test_approving_twice_is_409(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    idea_id = _manual_idea(api_client, project_id, "Chá para relaxar à noite")
    url = f"/api/v1/projects/{project_id}/ideas/{idea_id}/actions/approve"
    assert api_client.post(url).status_code == 200
    assert api_client.post(url).status_code == 409
    assert _count(tmp_path, Production) == 1


def test_reject_then_approve_is_409(api_client: TestClient) -> None:
    project_id = _project(api_client)
    idea_id = _manual_idea(api_client, project_id, "Ideia que vou rejeitar")
    base = f"/api/v1/projects/{project_id}/ideas/{idea_id}"
    assert api_client.post(f"{base}/actions/reject").json()["status"] == "rejected"
    assert api_client.post(f"{base}/actions/approve").status_code == 409
