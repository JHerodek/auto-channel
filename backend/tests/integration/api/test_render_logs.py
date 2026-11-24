"""Painel de logs do render (F3-T04, passo 4): eventos dos jobs do render, em ordem de tempo."""

import uuid
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.job_event import JobEvent
from autochannel.db.models.production import Production
from autochannel.db.models.render import Render
from tests.integration.api.test_compliance import _project


def test_render_logs_list_only_the_jobs_of_that_render_in_time_order(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    project = uuid.UUID(project_id)
    production_id, render_id, other_render_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    start = utcnow()
    seg = uuid.uuid4()
    other = uuid.uuid4()
    segment_job = Job(
        id=seg,
        project_id=project,
        type="render.segment",
        payload={},
        status="succeeded",
        run_after=start,
        idempotency_key=f"render.segment:{render_id}:0",
        created_at=start,
        updated_at=start,
    )
    other_job = Job(
        id=other,
        project_id=project,
        type="render.segment",
        payload={},
        status="succeeded",
        run_after=start,
        idempotency_key=f"render.segment:{other_render_id}:0",
        created_at=start,
        updated_at=start,
    )
    with sessionmaker(engine)() as session, session.begin():
        session.add(
            Production(
                id=production_id,
                project_id=project,
                working_title="Sono",
                status="RENDERING",
                target_duration_s=480,
                formats=["long_16x9"],
                created_at=start,
                updated_at=start,
            )
        )
        for rid in (render_id, other_render_id):
            session.add(
                Render(
                    id=rid,
                    project_id=project,
                    production_id=production_id,
                    variant="long_16x9",
                    version=1 if rid == render_id else 2,
                    timeline={},
                    timeline_hash="0" * 64,
                    status="done",
                    created_at=start,
                    updated_at=start,
                )
            )
        session.add_all([segment_job, other_job])
        session.flush()
        session.add_all(
            [
                JobEvent(job_id=seg, at=start + timedelta(seconds=2), level="info", message="fim"),
                JobEvent(job_id=seg, at=start, level="info", message="início"),
                JobEvent(job_id=other, at=start, level="warning", message="de outro render"),
            ]
        )

    body = api_client.get(
        f"/api/v1/projects/{project_id}/productions/{production_id}/renders/{render_id}/logs"
    ).json()

    assert [line["message"] for line in body] == ["início", "fim"]
    assert {line["job_type"] for line in body} == {"render.segment"}


def test_logs_of_an_unknown_render_are_404(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = uuid.uuid4()
    url = f"/api/v1/projects/{project_id}/productions/{production_id}/renders/{uuid.uuid4()}/logs"

    response = api_client.get(url)

    assert response.status_code == 404
