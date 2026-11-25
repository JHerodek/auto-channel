import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from autochannel.db.models.idea import Idea
from autochannel.db.models.job import Job
from autochannel.db.models.strategy_report import StrategyReport


def _project(client: TestClient) -> str:
    response = client.post("/api/v1/projects", json={"name": "Canal Sono"})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _session(tmp_path: Path):  # type: ignore[no-untyped-def]
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    return engine, sessionmaker(engine)


def test_search_answers_202_with_keywords_job(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    response = api_client.post(
        f"/api/v1/projects/{project_id}/strategy/keywords/actions/search",
        json={"seed": "sono profundo"},
    )
    assert response.status_code == 202, response.text
    assert "job_id" in response.json()

    engine, factory = _session(tmp_path)
    with factory() as session:
        job_type = session.scalar(select(Job.type).where(Job.type == "strategy.keywords"))
    engine.dispose()
    assert job_type == "strategy.keywords"


def test_search_rejects_too_short_seed(api_client: TestClient) -> None:
    project_id = _project(api_client)
    response = api_client.post(
        f"/api/v1/projects/{project_id}/strategy/keywords/actions/search",
        json={"seed": "x"},
    )
    assert response.status_code == 422


def test_read_without_report_is_empty_and_youtube_off(api_client: TestClient) -> None:
    project_id = _project(api_client)
    response = api_client.get(f"/api/v1/projects/{project_id}/strategy/keywords")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["report_id"] is None
    assert body["items"] == []
    assert body["youtube_suggest"] is False


def test_read_returns_latest_report_items(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    engine, factory = _session(tmp_path)
    with factory() as session:
        session.add(
            StrategyReport(
                project_id=uuid.UUID(project_id),
                kind="keywords",
                period="2026-11-24",
                content={
                    "seed": "sono",
                    "warnings": ["youtube.not_connected"],
                    "items": [
                        {
                            "term": "como dormir melhor",
                            "key": "como dormir melhor",
                            "score": 0.82,
                            "sources": ["llm", "youtube"],
                            "popularity": 0.7,
                            "in_titles": False,
                        }
                    ],
                },
                model="fake-model",
                applied=False,
            )
        )
        session.commit()
    engine.dispose()

    response = api_client.get(f"/api/v1/projects/{project_id}/strategy/keywords")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["seed"] == "sono"
    assert body["warnings"] == ["youtube.not_connected"]
    assert body["items"][0]["term"] == "como dormir melhor"
    assert body["items"][0]["score"] == 0.82
    assert body["items"][0]["popularity_source"] == "llm_estimate"  # a IA só estima


def test_create_idea_from_keyword_uses_trend_source(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    response = api_client.post(
        f"/api/v1/projects/{project_id}/strategy/keywords/actions/create-idea",
        json={"term": "como dormir melhor"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["source"] == "trend"
    assert body["title"] == "como dormir melhor"
    assert body["status"] == "new"

    engine, factory = _session(tmp_path)
    with factory() as session:
        count = session.scalar(select(func.count()).select_from(Idea).where(Idea.source == "trend"))
    engine.dispose()
    assert count == 1
