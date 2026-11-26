"""Editor de timeline (F3-T11a passo 5, T11b passo 2): rascunho, operações e desfazer pela API."""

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


def _seed_render(
    tmp_path: Path, project_id: str, production_id: str, *, variant: str = "long_16x9"
) -> None:
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    now = utcnow()
    scenes: list[SceneEntry] = []
    start = 0
    with sessionmaker(engine)() as session, session.begin():
        for index, frames in enumerate([102, 111]):
            clip = Asset(
                id=uuid.uuid4(),
                project_id=uuid.UUID(project_id),
                kind="video",
                storage_key=f"clips/{index}",
                mime="video/mp4",
                size_bytes=1,
                sha256=f"{index + 5}" * 64,
                duration_s=10.0,
                retention="until_published",
                created_at=now,
                updated_at=now,
            )
            session.add(clip)
            session.flush()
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
        timeline = Timeline(
            variant="short_9x16" if variant == "short_9x16" else "long_16x9",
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
                variant=variant,
                version=1,
                timeline=timeline.model_dump(mode="json"),
                timeline_hash="0" * 64,
                status="segments_done",
                created_at=now,
                updated_at=now,
            )
        )


def test_editor_opens_a_draft_from_the_render(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_render(tmp_path, project_id, production_id)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"

    body = api_client.get(base).json()

    assert body["version"] == 1
    assert [c["frame_count"] for c in body["document"]["clips"]] == [102, 111]
    assert body["can_undo"] is False


def test_split_then_stale_base_is_refused_then_undo_restores(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_render(tmp_path, project_id, production_id)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"
    api_client.get(base)

    split = api_client.post(
        f"{base}/ops",
        json={"base_version": 1, "op": {"op": "split", "clip": "c2", "at_frame": 150}},
    )
    assert split.status_code == 200, split.text
    assert len(split.json()["document"]["clips"]) == 3

    stale = api_client.post(
        f"{base}/ops",
        json={"base_version": 0, "op": {"op": "trim", "clip": "c1", "edge": "end", "delta": -5}},
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "timeline.stale"

    undone = api_client.post(f"{base}/actions/undo", json={"base_version": 1}).json()
    assert len(undone["document"]["clips"]) == 2
    assert undone["can_redo"] is True


def test_client_cannot_send_restore_or_malformed_ops(
    api_client: TestClient, tmp_path: Path
) -> None:
    """`restore` é interno do desfazer; operação malformada é 422, nunca 500."""
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_render(tmp_path, project_id, production_id)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"
    api_client.get(base)

    forged = api_client.post(
        f"{base}/ops",
        json={"base_version": 1, "op": {"op": "restore", "doc": {"clips": [], "fps": -1}}},
    )
    assert forged.status_code == 422
    assert forged.json()["code"] == "timeline.unknown_op"

    for op in (
        {"op": "trim", "clip": "c1", "delta": -5},  # sem `edge`
        {"op": "split", "clip": "c1"},  # sem `at_frame`
        {"op": "trim", "clip": "c1", "edge": "end", "delta": "x"},
    ):
        bad = api_client.post(f"{base}/ops", json={"base_version": 1, "op": op})
        assert bad.status_code == 422, (op, bad.text)

    assert len(api_client.get(base).json()["document"]["clips"]) == 2  # nada foi gravado


def test_edit_text_through_the_api_and_internal_ops_stay_internal(
    api_client: TestClient, tmp_path: Path
) -> None:
    """`edit_text` troca o texto no lugar; vazio é 422; `patch` (desfazer) não vem do cliente."""
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_render(tmp_path, project_id, production_id)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"
    api_client.get(base)
    added = api_client.post(
        f"{base}/ops",
        json={
            "base_version": 1,
            "op": {
                "op": "add_text",
                "start_frame": 0,
                "frame_count": 30,
                "text": "Dica",
                "preset": "title",
            },
        },
    ).json()
    text_id = added["document"]["texts"][0]["id"]

    edited = api_client.post(
        f"{base}/ops",
        json={"base_version": 1, "op": {"op": "edit_text", "id": text_id, "text": "Dica 2"}},
    )
    empty = api_client.post(
        f"{base}/ops",
        json={"base_version": 1, "op": {"op": "edit_text", "id": text_id, "text": ""}},
    )
    forged = api_client.post(
        f"{base}/ops", json={"base_version": 1, "op": {"op": "patch", "patch": ["=", {}]}}
    )

    assert edited.status_code == 200, edited.text
    assert edited.json()["document"]["texts"][0]["text"] == "Dica 2"
    assert empty.status_code == 422
    assert forged.status_code == 422
    assert forged.json()["code"] == "timeline.unknown_op"
