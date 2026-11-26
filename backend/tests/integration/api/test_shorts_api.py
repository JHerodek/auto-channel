"""Shorts pela API (F3-T01; tela no F3-T28): estado, roteiro curto, render 9:16 e modo vertical."""

import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.script import Script
from tests.integration.api.test_compliance import _project, _seed_review


def _base(project_id: str, production_id: str) -> str:
    return f"/api/v1/projects/{project_id}/productions/{production_id}/shorts"


def _jobs(tmp_path: Path, job_type: str) -> list[Job]:
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session:
        return list(session.scalars(select(Job).where(Job.type == job_type)).all())


def _add_short_script(
    tmp_path: Path, project_id: str, production_id: str, content: dict[str, bool] | None = None
) -> None:
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    now = utcnow()
    with sessionmaker(engine)() as session, session.begin():
        session.add(
            Script(
                id=uuid.uuid4(),
                project_id=uuid.UUID(project_id),
                production_id=uuid.UUID(production_id),
                version=1,
                kind="short",
                content=content or {},
                created_at=now,
                updated_at=now,
            )
        )


def test_state_starts_empty_with_blur_as_the_default_vertical_mode(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)

    body = api_client.get(_base(project_id, production_id)).json()

    assert body == {
        "can_generate_script": True,
        "script": None,
        "render": None,
        "vertical_mode": "blur_bg",
    }


def test_generating_the_short_script_enqueues_a_short_kind_job(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)

    response = api_client.post(f"{_base(project_id, production_id)}/actions/generate-script")

    assert response.status_code == 202, response.text
    jobs = _jobs(tmp_path, "script.generate")
    assert [job.payload for job in jobs] == [{"production_id": production_id, "kind": "short"}]


def test_rendering_without_a_short_script_is_refused(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)

    response = api_client.post(f"{_base(project_id, production_id)}/actions/render")

    assert response.status_code == 409
    assert response.json()["code"] == "script.short_missing"


def test_rendering_the_short_resolves_its_clips_first(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _add_short_script(tmp_path, project_id, production_id)

    response = api_client.post(f"{_base(project_id, production_id)}/actions/render")

    assert response.status_code == 202, response.text
    assert [job.payload for job in _jobs(tmp_path, "assets.resolve")] == [
        {"production_id": production_id, "kind": "short"}
    ]
    assert response.json()["warnings"] == []


def test_rendering_a_stale_short_warns(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _add_short_script(tmp_path, project_id, production_id, content={"stale": True})

    response = api_client.post(f"{_base(project_id, production_id)}/actions/render")

    assert response.status_code == 202, response.text
    assert response.json()["warnings"] == ["script.short_stale"]


def test_changing_the_vertical_mode_keeps_the_other_video_settings(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    api_client.put(
        f"/api/v1/projects/{project_id}/settings/video",
        json={"music_volume": 0.4, "vertical_mode": "blur_bg"},
    )

    response = api_client.put(
        f"{_base(project_id, production_id)}/vertical-mode", json={"mode": "crop_center"}
    )

    assert response.status_code == 200, response.text
    assert response.json()["vertical_mode"] == "crop_center"
    layer = api_client.get(f"/api/v1/projects/{project_id}/settings/video").json()
    assert layer["value"]["music_volume"] == 0.4  # a outra configuração de vídeo continua
