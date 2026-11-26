"""Vídeo por IA da cena (F3-T25): estimativa, confirmação do custo e limpeza do clipe antigo."""

import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.job import Job
from autochannel.db.models.scene import Scene
from tests.integration.api.test_compliance import _project, _seed_review
from tests.integration.api.test_scenes import _add_scene, _base

VEO = {"enabled": True, "preferred": ["veo"], "veo": {"model": "modelo-teste"}}


def _setup(api_client: TestClient, tmp_path: Path, settings: dict[str, object]) -> tuple[str, str]:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    scene_id = _add_scene(tmp_path, project_id, production_id)
    api_client.put(f"/api/v1/projects/{project_id}/settings/video_gen", json=settings)
    base = _base(project_id, production_id, scene_id)
    api_client.patch(base, json={"visual_source": "ai_video"})
    return base, scene_id


def _jobs(tmp_path: Path) -> list[Job]:
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session:
        return list(session.scalars(select(Job).where(Job.type == "assets.generate_video")).all())


def test_estimate_shows_cost_month_and_cap_without_calling_the_provider(
    api_client: TestClient, tmp_path: Path
) -> None:
    base, _ = _setup(api_client, tmp_path, VEO)

    body = api_client.post(base + "/actions/estimate-video").json()

    assert body["provider"] == "veo"
    assert body["seconds"] == 5  # a cena tem 8 s, o clipe do Veo tem 5 s
    assert body["cost_usd"] == 0.25
    assert body["month_cap_usd"] == 5.0
    assert body["month_spent_usd"] == 0.0
    assert body["would_exceed"] is False
    assert body["needs_confirmation"] is True


def test_paid_generation_needs_the_shown_cost(api_client: TestClient, tmp_path: Path) -> None:
    base, _ = _setup(api_client, tmp_path, VEO)

    missing = api_client.post(base + "/actions/generate-video", json={"confirm": True})
    lower = api_client.post(
        base + "/actions/generate-video", json={"confirm": True, "confirmed_cost_usd": 0.1}
    )

    assert missing.status_code == 409
    assert missing.json()["code"] == "video_gen.confirmation_required"
    assert lower.status_code == 409
    assert _jobs(tmp_path) == []


def test_paid_generation_with_the_right_cost_queues_one_limited_job(
    api_client: TestClient, tmp_path: Path
) -> None:
    base, _ = _setup(api_client, tmp_path, VEO)

    body = {"confirm": True, "confirmed_cost_usd": 0.25}
    first = api_client.post(base + "/actions/generate-video", json=body)
    again = api_client.post(base + "/actions/generate-video", json=body)

    assert first.status_code == 202, first.text
    assert again.json() == first.json()  # a mesma chave de idempotência: um só job
    (job,) = _jobs(tmp_path)
    assert job.rate_key is not None
    assert job.rate_key.startswith("veo:")


def test_a_cap_below_the_cost_blocks_the_generation(api_client: TestClient, tmp_path: Path) -> None:
    settings = {**VEO, "veo": {"model": "modelo-teste", "monthly_cap_usd": 0.1}}
    base, _ = _setup(api_client, tmp_path, settings)

    estimate = api_client.post(base + "/actions/estimate-video").json()
    response = api_client.post(
        base + "/actions/generate-video", json={"confirm": True, "confirmed_cost_usd": 0.25}
    )

    assert estimate["would_exceed"] is True
    assert response.status_code == 409
    assert response.json()["code"] == "budget.exceeded"


def test_free_provider_keeps_the_simple_confirmation_and_the_gpu_limit(
    api_client: TestClient, tmp_path: Path
) -> None:
    base, _ = _setup(api_client, tmp_path, {"enabled": True, "preferred": ["comfyui"]})

    refused = api_client.post(base + "/actions/generate-video", json={"confirm": False})
    accepted = api_client.post(base + "/actions/generate-video", json={"confirm": True})

    assert refused.status_code == 422
    assert accepted.status_code == 202
    (job,) = _jobs(tmp_path)
    assert job.rate_key == "comfyui:local"
    assert job.required_capability == "gpu"


def test_changing_the_visual_source_clears_the_old_clip(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    scene_id = _add_scene(tmp_path, project_id, production_id)
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    now = utcnow()
    with sessionmaker(engine)() as session, session.begin():
        asset = Asset(
            project_id=uuid.UUID(project_id),
            kind="video",
            storage_key="clips/x.mp4",
            mime="video/mp4",
            size_bytes=1,
            sha256="a" * 64,
            duration_s=3.0,
            retention="until_published",
            created_at=now,
            updated_at=now,
        )
        session.add(asset)
        session.flush()
        scene = session.get(Scene, uuid.UUID(scene_id))
        assert scene is not None
        scene.resolved_asset_id = asset.id

    api_client.patch(_base(project_id, production_id, scene_id), json={"visual_source": "ai_image"})

    with sessionmaker(engine)() as session:
        scene = session.get(Scene, uuid.UUID(scene_id))
        assert scene is not None
        assert scene.resolved_asset_id is None
