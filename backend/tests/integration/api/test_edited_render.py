"""Render final da versão editada, trava de publicação e o Short editável (ADR-019)."""

import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.render import Render
from autochannel.db.models.timeline_draft import TimelineDraft
from tests.integration.api.test_compliance import _project, _seed_review
from tests.integration.api.test_export import ANSWERS
from tests.integration.api.test_timeline_ops import _seed_render

TRIM = {"op": "trim", "clip": "c1", "edge": "end", "delta": -12}


def _session(tmp_path: Path) -> sessionmaker:  # type: ignore[type-arg]
    return sessionmaker(create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}"))


def _edited(api_client: TestClient, tmp_path: Path) -> tuple[str, str]:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_render(tmp_path, project_id, production_id)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}"
    api_client.get(f"{base}/timeline")
    trimmed = api_client.post(f"{base}/timeline/ops", json={"base_version": 1, "op": TRIM})
    assert trimmed.status_code == 200, trimmed.text
    return base, production_id


def _done_render_of_current_draft(tmp_path: Path, production_id: str) -> None:
    """O que o `timeline.build` + `render.assemble` deixam depois de renderizar a versão editada."""
    with _session(tmp_path)() as session, session.begin():
        draft = session.scalar(select(TimelineDraft).where(TimelineDraft.is_current.is_(True)))
        assert draft is not None
        now = utcnow()
        session.add(
            Render(
                id=uuid.uuid4(),
                project_id=draft.project_id,
                production_id=uuid.UUID(production_id),
                variant="long_16x9",
                version=2,
                timeline_draft_id=draft.id,
                timeline={},
                timeline_hash="e" * 64,
                status="done",
                created_at=now,
                updated_at=now,
            )
        )


def test_render_edited_version_enqueues_the_final_build_from_the_draft(
    api_client: TestClient, tmp_path: Path
) -> None:
    base, _ = _edited(api_client, tmp_path)

    response = api_client.post(f"{base}/timeline/actions/render", json={"base_version": 1})

    assert response.status_code == 202, response.text
    with _session(tmp_path)() as session:
        job = session.get(Job, uuid.UUID(response.json()["job_id"]))
        assert job is not None
        assert job.type == "timeline.build"
        # sem `draft_id`: o job usa o rascunho atual (e refaz o áudio antes, se preciso)
        assert job.payload == {"production_id": base.rsplit("/", 1)[1], "variant": "long_16x9"}


def test_export_is_refused_while_the_edits_are_not_rendered(
    api_client: TestClient, tmp_path: Path
) -> None:
    """Regressão: aprovar/exportar publicava o render antigo, sem as edições do editor."""
    base, production_id = _edited(api_client, tmp_path)
    assert api_client.put(f"{base}/compliance/answers", json=ANSWERS).status_code == 200

    refused = api_client.post(f"{base}/actions/export")
    assert refused.status_code == 409
    assert refused.json()["code"] == "timeline.edited_render_pending"

    _done_render_of_current_draft(tmp_path, production_id)
    accepted = api_client.post(f"{base}/actions/export")
    assert accepted.status_code == 200, accepted.text


def test_editor_render_does_not_count_as_a_new_base_for_the_rebase(
    api_client: TestClient, tmp_path: Path
) -> None:
    """O render feito do próprio rascunho não reaplica as edições sobre elas mesmas."""
    base, production_id = _edited(api_client, tmp_path)
    _done_render_of_current_draft(tmp_path, production_id)

    body = api_client.get(f"{base}/timeline").json()

    assert body["document"]["clips"][0]["frame_count"] == 90
    assert body["version"] == 1


def test_short_draft_is_edited_through_the_variant_query(
    api_client: TestClient, tmp_path: Path
) -> None:
    """Regressão: ops, desfazer, refazer e restaurar usavam sempre `long_16x9`."""
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_render(tmp_path, project_id, production_id, variant="short_9x16")
    timeline = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"
    short = "?variant=short_9x16"
    assert api_client.get(f"{timeline}{short}").status_code == 200

    trimmed = api_client.post(f"{timeline}/ops{short}", json={"base_version": 1, "op": TRIM})
    assert trimmed.status_code == 200, trimmed.text
    assert trimmed.json()["variant"] == "short_9x16"
    assert trimmed.json()["document"]["clips"][0]["frame_count"] == 90

    undone = api_client.post(f"{timeline}/actions/undo{short}", json={"base_version": 1})
    assert undone.status_code == 200, undone.text
    assert undone.json()["document"]["clips"][0]["frame_count"] == 102
    # o vídeo longo não tem render: o rascunho dele não existe e nada foi editado lá
    assert api_client.get(timeline).status_code == 409
    unknown = api_client.post(f"{timeline}/ops?variant=range", json={"base_version": 1, "op": TRIM})
    assert unknown.status_code == 422


def test_latest_render_ignores_range_previews(api_client: TestClient, tmp_path: Path) -> None:
    """Regressão: `GET /render` podia devolver uma prévia de trecho (versão própria) como o
    render da produção."""
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_render(tmp_path, project_id, production_id)
    with _session(tmp_path)() as session, session.begin():
        now = utcnow()
        session.add(
            Render(
                id=uuid.uuid4(),
                project_id=uuid.UUID(project_id),
                production_id=uuid.UUID(production_id),
                variant="range",
                version=7,
                timeline={},
                timeline_hash="r" * 64,
                status="done",
                created_at=now,
                updated_at=now,
            )
        )

    body = api_client.get(
        f"/api/v1/projects/{project_id}/productions/{production_id}/render"
    ).json()

    assert body["version"] == 1


def test_export_is_refused_when_the_rendered_edits_were_undone(
    api_client: TestClient, tmp_path: Path
) -> None:
    """Desfazer tudo depois de renderizar a versão editada: o render mais recente ainda tem as
    edições, então publicar exige renderizar de novo."""
    base, production_id = _edited(api_client, tmp_path)
    assert api_client.put(f"{base}/compliance/answers", json=ANSWERS).status_code == 200
    _done_render_of_current_draft(tmp_path, production_id)
    undone = api_client.post(f"{base}/timeline/actions/undo", json={"base_version": 1})
    assert undone.status_code == 200, undone.text

    refused = api_client.post(f"{base}/actions/export")

    assert refused.status_code == 409
    assert refused.json()["code"] == "timeline.edited_render_pending"
