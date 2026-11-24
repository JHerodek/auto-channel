"""Contador do re-render incremental (F3-T02): `GET …/render-plan`."""

import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.render import Render
from autochannel.render.timeline import Clip, SceneEntry, Timeline, TimelineAudio, TimelineProfile
from tests.integration.api.test_compliance import _project, _seed_review


def _session_factory(tmp_path: Path) -> sessionmaker:  # type: ignore[type-arg]
    return sessionmaker(create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}"))


def test_render_plan_is_zero_without_a_render(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)

    body = api_client.get(
        f"/api/v1/projects/{project_id}/productions/{production_id}/render-plan"
    ).json()

    assert body == {"total": 0, "to_render": 0, "cached": 0}


def test_render_plan_counts_every_scene_of_the_latest_render(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    factory = _session_factory(tmp_path)
    now = utcnow()
    scenes: list[SceneEntry] = []
    clip_ids: list[uuid.UUID] = []
    start = 0
    with factory() as session, session.begin():
        for index, frames in enumerate([102, 111]):
            clip = Asset(
                id=uuid.uuid4(),
                project_id=uuid.UUID(project_id),
                kind="video",
                storage_key=f"clips/{index}",
                mime="video/mp4",
                size_bytes=1,
                sha256=f"{index}" * 64,
                retention="until_published",
                created_at=now,
                updated_at=now,
            )
            session.add(clip)
            clip_ids.append(clip.id)
            scenes.append(
                SceneEntry(
                    scene_id=uuid.uuid4(),
                    index=index,
                    start_frame=start,
                    frame_count=frames,
                    clip=Clip(asset_id=clip.id, in_s=0.0, motion="fit"),
                )
            )
            start += frames
        session.flush()
        timeline = Timeline(
            profile=TimelineProfile(width=1280, height=720, fps=30),
            audio=TimelineAudio(asset_id=uuid.uuid4(), duration_s=start / 30),
            scenes=scenes,
            total_frames=start,
        )
        session.add(
            Render(
                id=uuid.uuid4(),
                project_id=uuid.UUID(project_id),
                production_id=uuid.UUID(production_id),
                variant="long_16x9",
                version=1,
                timeline=timeline.model_dump(mode="json"),
                timeline_hash="0" * 64,
                status="pending",
                created_at=now,
                updated_at=now,
            )
        )

    body = api_client.get(
        f"/api/v1/projects/{project_id}/productions/{production_id}/render-plan"
    ).json()

    assert body == {"total": 2, "to_render": 2, "cached": 0}
