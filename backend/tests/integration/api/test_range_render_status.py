"""Status do último trecho (F3-T21): o MP4 que sumiu não é devolvido como disponível."""

import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.production import Production
from autochannel.db.models.render import Render
from tests.integration.api.test_compliance import _project, _seed_review


def _range_render(project: uuid.UUID, production: uuid.UUID, asset: uuid.UUID) -> Render:
    now = utcnow()
    timeline = {
        "version": 1,
        "variant": "long_16x9",
        "profile": {"width": 1280, "height": 720, "fps": 30},
        "audio": {
            "asset_id": str(uuid.uuid4()),
            "duration_s": 2.0,
            "cut_start_s": 1.0,
            "cut_duration_s": 2.0,
        },
        "scenes": [],
        "total_frames": 60,
        "video_cut": {"offset_frames": 0, "frames": 60},
    }
    return Render(
        id=uuid.uuid4(),
        project_id=project,
        production_id=production,
        variant="range",
        version=1,
        timeline=timeline,
        timeline_hash="0" * 64,
        status="done",
        output_asset_id=asset,
        created_at=now,
        updated_at=now,
    )


def test_a_range_whose_file_is_gone_reports_expired(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session, session.begin():
        session.add(
            _range_render(uuid.UUID(project_id), uuid.UUID(production_id), uuid.uuid4())
        )  # o asset apontado não existe (removido pela limpeza)

    body = api_client.get(
        f"/api/v1/projects/{project_id}/productions/{production_id}/timeline/range-render"
    ).json()

    assert body["status"] == "expired"
    assert body["asset_id"] is None
    assert body["start_frame"] == 30  # 1,0 s a 30 fps
    assert body["end_frame"] == 90  # o trecho pedido, não o alargado (60 quadros)


def test_a_video_without_a_measured_duration_is_refused_by_the_draft(
    api_client: TestClient, tmp_path: Path
) -> None:
    """Clipe de vídeo sem duração medida: o rascunho não sai com a checagem de loop no escuro."""
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session, session.begin():
        production = session.get(Production, uuid.UUID(production_id))
        assert production is not None
        script = production.current_script_id
        assert script is not None
        asset = Asset(
            id=uuid.uuid4(),
            project_id=uuid.UUID(project_id),
            kind="video",
            storage_backend="local",
            storage_key="clips/sem-duracao.mp4",
            mime="video/mp4",
            size_bytes=1,
            sha256="2" * 64,
            duration_s=None,
            retention="until_published",
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        session.add(asset)
        session.add(
            Render(
                id=uuid.uuid4(),
                project_id=uuid.UUID(project_id),
                production_id=uuid.UUID(production_id),
                variant="long_16x9",
                version=1,
                timeline={
                    "version": 1,
                    "variant": "long_16x9",
                    "profile": {"width": 1280, "height": 720, "fps": 30},
                    "audio": {"asset_id": str(uuid.uuid4()), "duration_s": 2.0},
                    "scenes": [
                        {
                            "scene_id": str(uuid.uuid4()),
                            "index": 0,
                            "start_frame": 0,
                            "frame_count": 60,
                            "clip": {"asset_id": str(asset.id), "in_s": 0.0, "motion": "fit"},
                        }
                    ],
                    "total_frames": 60,
                },
                timeline_hash="1" * 64,
                status="segments_done",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )

    response = api_client.get(f"/api/v1/projects/{project_id}/productions/{production_id}/timeline")

    assert response.status_code == 422
    assert response.json()["code"] == "timeline.clip_duration_unknown"
