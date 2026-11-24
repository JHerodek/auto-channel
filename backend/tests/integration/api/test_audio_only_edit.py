"""Edição só de áudio (F3-T19, passo 3): refaz o áudio mestre, sem re-render de segmentos."""

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from autochannel.db.models.job import Job
from tests.integration.api.test_compliance import _project, _seed_review
from tests.integration.api.test_timeline_ops import _seed_render


def _jobs(tmp_path: Path, job_type: str) -> list[Job]:
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session:
        return list(session.scalars(select(Job).where(Job.type == job_type)).all())


def test_audio_edit_enqueues_only_the_master_remix(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_render(tmp_path, project_id, production_id)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"
    api_client.get(base)

    response = api_client.post(
        f"{base}/ops",
        json={
            "base_version": 1,
            "op": {"op": "set_audio", "music_volume": 0.18, "fade_out_frames": 45},
        },
    )

    assert response.status_code == 200, response.text
    remix = _jobs(tmp_path, "audio.master")
    assert len(remix) == 1
    assert remix[0].payload["mix"] == {
        "music_volume": 0.18,
        "fade_out_frames": 45,
        "scene_volumes": {},
    }
    assert _jobs(tmp_path, "render.segment") == []  # nenhum segmento de vídeo foi refeito


def test_repeating_the_same_audio_edit_does_not_remix_again(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_render(tmp_path, project_id, production_id)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"
    api_client.get(base)
    op = {"op": "set_audio", "duck_ratio": 4}

    api_client.post(f"{base}/ops", json={"base_version": 1, "op": op})
    api_client.post(
        f"{base}/ops", json={"base_version": 2, "op": {"op": "set_audio", "duck_ratio": 4}}
    )

    assert len(_jobs(tmp_path, "audio.master")) == 1


def test_clip_volume_remixes_the_narration_of_that_scene(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_render(tmp_path, project_id, production_id)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"
    document = api_client.get(base).json()["document"]
    first_clip = document["clips"][0]

    response = api_client.post(
        f"{base}/ops",
        json={
            "base_version": 1,
            "op": {"op": "set_volume", "clip": first_clip["id"], "volume": 0.5},
        },
    )

    assert response.status_code == 200, response.text
    remix = _jobs(tmp_path, "audio.master")
    assert len(remix) == 1
    assert remix[0].payload["mix"]["scene_volumes"] == {first_clip["scene_id"]: 0.5}
