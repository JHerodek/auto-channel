import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.voiceover import Voiceover


def _seed(client: TestClient, tmp_path: Path) -> tuple[str, str, str, str]:
    """Produção com 2 cenas; só a primeira tem clipe. Devolve (projeto, produção, cena1, cena2)."""
    project = str(
        client.post("/api/v1/projects", json={"name": "Canal", "slug": "storyboard"}).json()["id"]
    )
    production_id, script_id = uuid.uuid4(), uuid.uuid4()
    scene_ids = [uuid.uuid4(), uuid.uuid4()]
    clip_id = uuid.uuid4()
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    now = utcnow()
    with sessionmaker(engine)() as session, session.begin():
        session.add(
            Production(
                id=production_id,
                project_id=uuid.UUID(project),
                working_title="Sono",
                status="PRODUCING",
                current_script_id=script_id,
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()
        session.add(
            Script(
                id=script_id,
                project_id=uuid.UUID(project),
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
                project_id=uuid.UUID(project),
                kind="video",
                storage_key="clips/a.mp4",
                mime="video/mp4",
                size_bytes=1,
                sha256="a" * 64,
                duration_s=4.0,
                source={
                    "provider": "pexels",
                    "author": "Ana",
                    "license": "Pexels License",
                    "url": "https://example.test/clip",
                    "attribution_required": True,
                },
                retention="until_published",
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()
        for position, scene_id in enumerate(scene_ids):
            session.add(
                Scene(
                    id=scene_id,
                    project_id=uuid.UUID(project),
                    script_id=script_id,
                    position=position,
                    section="body",
                    narration_text="Uma narração suficientemente longa.",
                    target_duration_s=2.0,
                    resolved_asset_id=clip_id if position == 0 else None,
                    content_hash="x",
                    created_at=now,
                    updated_at=now,
                )
            )
        session.add(
            Voiceover(
                project_id=uuid.UUID(project),
                production_id=production_id,
                script_id=script_id,
                provider="fake",
                scene_audio=[
                    {"scene_id": str(scene_ids[0]), "asset_id": str(clip_id), "duration_s": 2.5}
                ],
                word_timings=[],
                created_at=now,
                updated_at=now,
            )
        )
    return project, str(production_id), str(scene_ids[0]), str(scene_ids[1])


def test_storyboard_lists_scenes_with_clip_audio_and_attribution(
    api_client: TestClient, tmp_path: Path
) -> None:
    project, production, first, second = _seed(api_client, tmp_path)

    items = api_client.get(f"/api/v1/projects/{project}/productions/{production}/storyboard").json()

    assert [item["scene_id"] for item in items] == [first, second]
    assert items[0]["clip_url"].endswith("/content")
    assert items[0]["audio_duration_s"] == 2.5
    assert items[0]["attribution"]["author"] == "Ana"
    assert items[0]["poster_url"] is None  # pôster ainda não foi gerado
    assert items[1]["clip_url"] is None
    assert items[1]["audio_url"] is None


def test_search_action_answers_202_with_a_job(api_client: TestClient, tmp_path: Path) -> None:
    project, production, _, second = _seed(api_client, tmp_path)

    response = api_client.post(
        f"/api/v1/projects/{project}/productions/{production}/scenes/{second}/actions/search",
        json={"query": "calm sea"},
    )

    assert response.status_code == 202
    assert "job_id" in response.json()


def test_pick_action_for_a_foreign_scene_is_404(api_client: TestClient, tmp_path: Path) -> None:
    project, production, _, _ = _seed(api_client, tmp_path)

    response = api_client.post(
        f"/api/v1/projects/{project}/productions/{production}/scenes/{uuid.uuid4()}/actions/pick",
        json={"query": "calm sea", "external_id": "123"},
    )

    assert response.status_code == 404


def test_pick_action_enqueues_assets_pick_job(api_client: TestClient, tmp_path: Path) -> None:
    project, production, _, second = _seed(api_client, tmp_path)

    response = api_client.post(
        f"/api/v1/projects/{project}/productions/{production}/scenes/{second}/actions/pick",
        json={"query": "calm sea", "external_id": "123"},
    )

    assert response.status_code == 202
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session:
        types = [job.type for job in session.query(Job).all()]
    assert "assets.pick" in types
