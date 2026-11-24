"""Renderizar trecho pela API (F3-T21, passo 2): valida o intervalo e enfileira o render."""

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from autochannel.db.models.job import Job
from tests.integration.api.test_compliance import _project, _seed_review
from tests.integration.api.test_timeline_ops import _seed_render


def _base(project_id: str, production_id: str) -> str:
    return f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"


def test_render_range_enqueues_a_high_priority_timeline_build(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_render(tmp_path, project_id, production_id)
    base = _base(project_id, production_id)
    api_client.get(base)

    response = api_client.post(
        f"{base}/actions/render-range", json={"start_frame": 0, "end_frame": 120}
    )

    assert response.status_code == 202, response.text
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session:
        jobs = session.scalars(select(Job).where(Job.type == "timeline.build")).all()
    assert len(jobs) == 1
    assert jobs[0].priority == 10
    assert jobs[0].payload["range"] == {"start_frame": 0, "end_frame": 120}


def test_range_outside_the_timeline_is_refused_before_queueing(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_render(tmp_path, project_id, production_id)
    base = _base(project_id, production_id)
    api_client.get(base)

    response = api_client.post(
        f"{base}/actions/render-range", json={"start_frame": 0, "end_frame": 400}
    )

    assert response.status_code == 422
    assert response.json()["code"] == "range.out_of_timeline"  # o limite de 10 s: ver test_range.py


def test_range_render_status_is_empty_before_any_range_was_asked(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_render(tmp_path, project_id, production_id)

    response = api_client.get(f"{_base(project_id, production_id)}/range-render")

    assert response.status_code == 200, response.text
    assert response.json() == {
        "status": None,
        "asset_id": None,
        "start_frame": None,
        "end_frame": None,
    }
