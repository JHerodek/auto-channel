"""Mídia da prévia do editor (F3-T14, passo 4): abrir o editor enfileira só o que falta."""

import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from tests.integration.api.test_compliance import _project


def _seed_clip(tmp_path: Path, project_id: str) -> tuple[str, str]:
    """Produção com roteiro atual, uma cena que aponta para um clipe de vídeo."""
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    project = uuid.UUID(project_id)
    production_id, script_id, clip_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = utcnow()
    with sessionmaker(engine)() as session, session.begin():
        session.add(
            Production(
                id=production_id,
                project_id=project,
                working_title="Sono",
                status="REVIEW",
                target_duration_s=6.0,
                current_script_id=script_id,
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()
        session.add(
            Script(
                id=script_id,
                project_id=project,
                production_id=production_id,
                version=1,
                kind="long",
                content={},
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()
        session.add(
            Asset(
                id=clip_id,
                project_id=project,
                kind="video",
                storage_backend="local",
                storage_key="clips/a.mp4",
                mime="video/mp4",
                size_bytes=1,
                sha256="a" * 64,
                duration_s=4.0,
                width=640,
                height=360,
                retention="until_published",
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()
        session.add(
            Scene(
                id=uuid.uuid4(),
                project_id=project,
                script_id=script_id,
                position=0,
                section="body",
                narration_text="Uma narração suficientemente longa.",
                visual_query_en="calm",
                target_duration_s=2.0,
                content_hash="h",
                resolved_asset_id=clip_id,
                created_at=now,
                updated_at=now,
            )
        )
    return str(production_id), str(clip_id)


def _proxy_jobs(tmp_path: Path) -> list[Job]:
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session:
        return list(session.scalars(select(Job).where(Job.type == "proxy.build")).all())


def test_opening_the_editor_enqueues_one_proxy_job_per_clip_and_reopening_does_not(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id, clip_id = _seed_clip(tmp_path, project_id)
    url = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline/media"

    first = api_client.get(url)
    assert first.status_code == 200, first.text
    body = first.json()
    assert [c["asset_id"] for c in body["clips"]] == [clip_id]
    assert body["clips"][0]["proxy_asset_id"] is None
    assert body["pending"] is True
    jobs = _proxy_jobs(tmp_path)
    assert len(jobs) == 1
    assert jobs[0].payload == {"production_id": production_id, "asset_id": clip_id}
    assert jobs[0].priority == 200  # baixa prioridade: não compete com o render
    assert jobs[0].required_capability == "ffmpeg"

    second = api_client.get(url)
    assert second.status_code == 200, second.text
    assert len(_proxy_jobs(tmp_path)) == 1  # reabrir não enfileira de novo
