"""Volume da trilha no documento recém-aberto: o do mestre ou o do projeto, nunca 0,25 fixo."""

import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.production import Production
from autochannel.db.models.voiceover import Voiceover
from tests.integration.api.test_audio_only_edit import _jobs
from tests.integration.api.test_compliance import _project, _seed_review
from tests.integration.api.test_timeline_ops import _seed_render


def _seed_master(tmp_path: Path, production_id: str, music_volume: float) -> None:
    """Mestre feito sem rascunho, mixado com o volume de trilha do projeto."""
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session, session.begin():
        production = session.get(Production, uuid.UUID(production_id))
        assert production is not None
        voiceover = Voiceover(
            project_id=production.project_id,
            production_id=production.id,
            script_id=production.current_script_id,
            provider="fake",
            scene_audio=[],
            word_timings=[],
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        session.add(voiceover)
        session.flush()
        session.add(
            AudioMaster(
                project_id=production.project_id,
                production_id=production.id,
                variant="long_16x9",
                voiceover_id=voiceover.id,
                mix_params={"music_volume": music_volume, "edit": None},
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )


def test_new_document_takes_the_music_volume_the_master_applies(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_render(tmp_path, project_id, production_id)
    _seed_master(tmp_path, production_id, 0.4)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"

    document = api_client.get(base).json()["document"]

    assert document["audio"]["music_volume"] == 0.4


def test_new_document_without_master_takes_the_project_music_volume(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_render(tmp_path, project_id, production_id)
    saved = api_client.put(
        f"/api/v1/projects/{project_id}/settings/video", json={"music_volume": 0.6}
    )
    assert saved.status_code == 200, saved.text
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"

    document = api_client.get(base).json()["document"]

    assert document["audio"]["music_volume"] == 0.6


def test_opening_and_dismissing_does_not_remix_a_master_with_another_volume(
    api_client: TestClient, tmp_path: Path
) -> None:
    """O mestre já aplica 0,4: o documento nasce igual e nada pede remontagem do áudio."""
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_render(tmp_path, project_id, production_id)
    _seed_master(tmp_path, production_id, 0.4)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"
    api_client.get(base)

    restored = api_client.post(f"{base}/versions/1/actions/restore", json={"base_version": 1})

    assert restored.status_code == 200, restored.text
    assert [job for job in _jobs(tmp_path, "audio.master") if job.status == "queued"] == []
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session:
        assert session.scalar(select(AudioMaster)) is not None
