"""Mídia do Estúdio (F1-T26a): render mais recente e regeneração da narração."""

import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select, update
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.render import Render
from tests.integration.api.test_compliance import _project, _seed_review


def _session_factory(tmp_path: Path) -> sessionmaker:  # type: ignore[type-arg]
    return sessionmaker(create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}"))


def test_render_is_none_until_a_render_exists(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)

    body = api_client.get(
        f"/api/v1/projects/{project_id}/productions/{production_id}/render"
    ).json()

    assert body == {"status": "none", "version": None, "duration_s": None, "output_url": None}


def test_done_render_points_to_its_asset_content(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    asset_id = uuid.uuid4()
    now = utcnow()
    factory = _session_factory(tmp_path)
    with factory() as session, session.begin():
        session.add(
            Asset(
                id=asset_id,
                project_id=uuid.UUID(project_id),
                kind="render",
                storage_key="renders/out.mp4",
                mime="video/mp4",
                size_bytes=1,
                sha256="0" * 64,
                retention="until_published",
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()
        session.add(
            Render(
                id=uuid.uuid4(),
                project_id=uuid.UUID(project_id),
                production_id=uuid.UUID(production_id),
                variant="long_16x9",
                version=2,
                timeline={},
                timeline_hash="0" * 64,
                status="done",
                output_asset_id=asset_id,
                duration_s=4.7,
                created_at=now,
                updated_at=now,
            )
        )

    body = api_client.get(
        f"/api/v1/projects/{project_id}/productions/{production_id}/render"
    ).json()

    assert body["status"] == "done"
    assert body["version"] == 2
    assert body["duration_s"] == 4.7
    assert body["output_url"] == f"/api/v1/projects/{project_id}/assets/{asset_id}/content"


def test_voice_regeneration_is_refused_in_review(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)

    response = api_client.post(
        f"/api/v1/projects/{project_id}/productions/{production_id}/voice/actions/regenerate"
    )

    assert response.status_code == 409
    assert response.json()["code"] == "voice.not_regenerable"


def test_voice_regeneration_queues_the_synthesis_job(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    factory = _session_factory(tmp_path)
    with factory() as session, session.begin():
        session.execute(
            update(Production)
            .where(Production.id == uuid.UUID(production_id))
            .values(status="PRODUCING")
        )

    response = api_client.post(
        f"/api/v1/projects/{project_id}/productions/{production_id}/voice/actions/regenerate"
    )

    assert response.status_code == 202, response.text
    with factory() as session:
        job = session.scalar(select(Job).where(Job.type == "voice.synthesize"))
    assert job is not None
    assert job.payload["production_id"] == production_id
    assert str(job.id) == response.json()["job_id"]
