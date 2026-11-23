"""Aba Cenas (F3-T03): travar, editar o termo, enviar clipe próprio e re-renderizar."""

import asyncio
import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.scene import Scene
from autochannel.render.ffmpeg.run import run_checked
from tests.integration.api.test_compliance import _project, _seed_review


def _add_scene(tmp_path: Path, project_id: str, production_id: str) -> str:
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    scene_id = uuid.uuid4()
    now = utcnow()
    with sessionmaker(engine)() as session, session.begin():
        from autochannel.db.models.production import Production

        production = session.get(Production, uuid.UUID(production_id))
        assert production is not None
        assert production.current_script_id is not None
        session.add(
            Scene(
                id=scene_id,
                project_id=uuid.UUID(project_id),
                script_id=production.current_script_id,
                position=0,
                section="hook",
                narration_text="Uma narração clara para o gancho do vídeo.",
                caption_text="Legenda",
                visual_query_en="calm bedroom at night",
                target_duration_s=8.0,
                content_hash="0" * 64,
                created_at=now,
                updated_at=now,
            )
        )
    return str(scene_id)


def _base(project_id: str, production_id: str, scene_id: str) -> str:
    return f"/api/v1/projects/{project_id}/productions/{production_id}/scenes/{scene_id}"


async def _mp4(path: Path) -> bytes:
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=320x240:rate=30:duration=1",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        timeout_s=120,
    )
    return await asyncio.to_thread(path.read_bytes)


def test_locking_a_scene_is_saved(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    scene_id = _add_scene(tmp_path, project_id, production_id)

    response = api_client.patch(_base(project_id, production_id, scene_id), json={"locked": True})

    assert response.status_code == 200, response.text
    assert response.json()["locked"] is True


def test_changing_the_query_changes_the_content_hash(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    scene_id = _add_scene(tmp_path, project_id, production_id)

    response = api_client.patch(
        _base(project_id, production_id, scene_id),
        json={"visual_query_en": "sunrise over a quiet lake"},
    )

    body = response.json()
    assert body["visual_query_en"] == "sunrise over a quiet lake"
    assert body["content_hash"] != "0" * 64


async def test_uploaded_mp4_becomes_the_scene_clip(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    scene_id = _add_scene(tmp_path, project_id, production_id)
    data = await _mp4(tmp_path / "upload.mp4")

    response = api_client.post(
        _base(project_id, production_id, scene_id) + "/actions/upload",
        files={"file": ("meu-clipe.mp4", data, "video/mp4")},
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["asset_override_id"] is not None
    assert body["content_hash"] != "0" * 64


def test_unsupported_file_is_refused(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    scene_id = _add_scene(tmp_path, project_id, production_id)

    response = api_client.post(
        _base(project_id, production_id, scene_id) + "/actions/upload",
        files={"file": ("programa.exe", b"MZ", "application/octet-stream")},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "scene.invalid_media"


def test_rerender_is_accepted_as_a_job(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    scene_id = _add_scene(tmp_path, project_id, production_id)

    response = api_client.post(_base(project_id, production_id, scene_id) + "/actions/rerender")

    assert response.status_code == 202
    assert "job_id" in response.json()


def test_generating_a_video_needs_explicit_confirmation(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    scene_id = _add_scene(tmp_path, project_id, production_id)
    base = _base(project_id, production_id, scene_id)
    api_client.patch(base, json={"visual_source": "ai_video"})

    refused = api_client.post(base + "/actions/generate-video", json={"confirm": False})
    accepted = api_client.post(base + "/actions/generate-video", json={"confirm": True})

    assert refused.status_code == 422
    assert refused.json()["code"] == "video_gen.confirmation_required"
    assert accepted.status_code == 202
