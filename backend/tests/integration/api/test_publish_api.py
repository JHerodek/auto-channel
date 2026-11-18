"""Publicação no Estúdio (F1-T26b): validação de SEO, agendamento com data e status do canal."""

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.social_account import SocialAccount
from tests.integration.api.test_compliance import _project, _seed_review

SEO = {"title": "Sono", "description": "Texto", "tags": ["sono"], "hashtags": [], "category": ""}


def _base(project_id: str, production_id: str) -> str:
    return f"/api/v1/projects/{project_id}/productions/{production_id}"


def _answer_compliance(api_client: TestClient, project_id: str, production_id: str) -> None:
    api_client.put(
        f"{_base(project_id, production_id)}/compliance/answers",
        json={
            "synthetic_content": False,
            "synthetic_reviewed": True,
            "made_for_kids": False,
            "kids_reviewed": True,
        },
    )


def test_seo_validation_flags_a_title_over_100_characters(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)

    body = {**SEO, "title": "x" * 101}
    response = api_client.post(f"{_base(project_id, production_id)}/seo/validate", json=body)

    assert response.status_code == 200, response.text
    assert "title_too_long" in response.json()["problems"]
    assert response.json()["title_chars"] == 101


def test_editing_the_seo_keeps_the_compliance_answers(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    base = _base(project_id, production_id)
    answers = {
        "synthetic_content": True,
        "synthetic_reviewed": True,
        "made_for_kids": False,
        "kids_reviewed": True,
    }
    assert api_client.put(f"{base}/compliance/answers", json=answers).status_code == 200

    edited = api_client.put(f"{base}/seo", json={**SEO, "title": "Outro título"})

    assert edited.status_code == 200, edited.text
    assert edited.json()["synthetic_content"] is True
    items = {i["code"]: i["status"] for i in api_client.get(f"{base}/compliance").json()["items"]}
    assert items["made_for_kids"] == "ok"
    assert items["synthetic_disclosure"] == "ok"


def test_schedule_action_queues_the_publish_date_in_utc(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _answer_compliance(api_client, project_id, production_id)
    when = (utcnow() + timedelta(days=2)).replace(microsecond=0)

    response = api_client.post(
        f"{_base(project_id, production_id)}/actions/schedule",
        json={"scheduled_at": when.isoformat()},
    )

    assert response.status_code == 200, response.text
    factory = sessionmaker(create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}"))
    with factory() as session:
        job = session.scalar(select(Job).where(Job.type == "publish.schedule"))
    assert job is not None
    assert datetime.fromisoformat(job.payload["publish_at"]) == when.replace(tzinfo=UTC)


def test_schedule_in_the_past_is_refused(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _answer_compliance(api_client, project_id, production_id)  # conformidade vem antes da data
    past = (utcnow() - timedelta(hours=1)).isoformat()

    response = api_client.post(
        f"{_base(project_id, production_id)}/actions/schedule", json={"scheduled_at": past}
    )

    assert response.status_code == 422
    assert response.json()["code"] == "schedule.in_past"


def test_publishing_status_reports_the_connected_youtube_account(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    factory = sessionmaker(create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}"))
    with factory() as session, session.begin():
        session.add(
            SocialAccount(
                id=uuid.uuid4(),
                project_id=uuid.UUID(project_id),
                platform="youtube",
                external_account_id="UC-canal",
                status="connected",
                connected_at=utcnow(),
                extra={"api_audit_approved": False},
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )

    body = api_client.get(f"/api/v1/projects/{project_id}/publishing-status").json()

    assert body == {"youtube": {"connected": True, "audit_approved": False}}


def test_regenerate_thumbnails_queues_the_generation_job(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)

    response = api_client.post(f"{_base(project_id, production_id)}/thumbnails/actions/regenerate")

    assert response.status_code == 202, response.text
    factory = sessionmaker(create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}"))
    with factory() as session:
        job = session.scalar(select(Job).where(Job.type == "thumbnail.generate"))
    assert job is not None
    assert job.payload["production_id"] == production_id
    assert job.rate_key is not None  # LLM calls always go through the rate limiter


def _seo_jobs(tmp_path: Path) -> list[Job]:
    factory = sessionmaker(create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}"))
    with factory() as session:
        return list(session.scalars(select(Job).where(Job.type == "seo.generate")))


def test_regenerate_seo_queues_the_generation_job(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)

    response = api_client.post(f"{_base(project_id, production_id)}/seo/actions/regenerate")

    assert response.status_code == 202, response.text
    jobs = _seo_jobs(tmp_path)
    assert len(jobs) == 1
    assert response.json() == {"job_id": str(jobs[0].id)}
    assert jobs[0].payload["production_id"] == production_id
    assert str(jobs[0].project_id).replace("-", "") == project_id.replace("-", "")
    assert jobs[0].rate_key is not None  # LLM calls always go through the rate limiter


def test_regenerate_seo_twice_queues_two_jobs(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    url = f"{_base(project_id, production_id)}/seo/actions/regenerate"

    first = api_client.post(url)
    second = api_client.post(url)

    assert first.status_code == second.status_code == 202
    assert first.json()["job_id"] != second.json()["job_id"]
    assert len(_seo_jobs(tmp_path)) == 2


def test_regenerate_seo_of_another_project_is_404(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    created = api_client.post("/api/v1/projects", json={"name": "Outro", "slug": "outro"})
    assert created.status_code == 201, created.text
    other = created.json()["id"]

    response = api_client.post(f"{_base(other, production_id)}/seo/actions/regenerate")

    assert response.status_code == 404
    assert response.json()["code"] == "production.not_found"
    assert _seo_jobs(tmp_path) == []


def test_regenerate_seo_outside_review_is_409(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    factory = sessionmaker(create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}"))
    with factory() as session, session.begin():
        production = session.get(Production, uuid.UUID(production_id))
        assert production is not None
        production.status = "PRODUCING"

    response = api_client.post(f"{_base(project_id, production_id)}/seo/actions/regenerate")

    assert response.status_code == 409
    assert response.json()["code"] == "seo.regenerate_invalid_state"
    assert _seo_jobs(tmp_path) == []
