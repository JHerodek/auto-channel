"""Rebase ao regenerar o render (F3-T20, passo 3): edições sobrevivem; cenas removidas saem."""

import uuid
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.production import Production
from autochannel.db.models.render import Render
from autochannel.db.models.scene import Scene
from autochannel.db.models.timeline_draft import TimelineDraft
from autochannel.domain.timeline_drafts import OPS_PER_VERSION
from autochannel.render.timeline import Clip, SceneEntry, Timeline, TimelineAudio, TimelineProfile
from tests.integration.api.test_compliance import _project, _seed_review


def _add_scene(
    session: Session,
    project: uuid.UUID,
    script: uuid.UUID,
    scene_id: str,
    position: int,
    narration: str,
    content_hash: str,
) -> None:
    now = utcnow()
    session.add(
        Scene(
            id=uuid.UUID(scene_id),
            project_id=project,
            script_id=script,
            position=position,
            section="body",
            narration_text=narration,
            visual_query_en="calm room",
            target_duration_s=3.0,
            content_hash=content_hash,
            created_at=now,
            updated_at=now,
        )
    )


def _render(
    session: Session,
    project: uuid.UUID,
    production: uuid.UUID,
    version: int,
    clips: list[tuple[str, str, int]],
) -> None:
    """Render com um clipe por (cena, asset, quadros). Os assets já existem."""
    now = utcnow()
    entries: list[SceneEntry] = []
    start = 0
    for index, (scene_id, asset_id, frames) in enumerate(clips):
        entries.append(
            SceneEntry(
                scene_id=uuid.UUID(scene_id),
                index=index,
                start_frame=start,
                frame_count=frames,
                clip=Clip(asset_id=uuid.UUID(asset_id), in_s=0.0, motion="fit"),
            )
        )
        start += frames
    timeline = Timeline(
        profile=TimelineProfile(width=1280, height=720, fps=30),
        audio=TimelineAudio(asset_id=uuid.uuid4(), duration_s=start / 30),
        scenes=entries,
        total_frames=start,
    )
    session.add(
        Render(
            id=uuid.uuid4(),
            project_id=project,
            production_id=production,
            variant="long_16x9",
            version=version,
            timeline=timeline.model_dump(mode="json"),
            timeline_hash=f"{version:064x}",
            status="segments_done",
            created_at=now,
            updated_at=now,
        )
    )


S1, S2, S3 = str(uuid.UUID(int=1)), str(uuid.UUID(int=2)), str(uuid.UUID(int=3))
A1, A2, A3 = str(uuid.UUID(int=101)), str(uuid.UUID(int=102)), str(uuid.UUID(int=103))


def test_edits_survive_a_new_render_and_removed_scenes_drop_out(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    project, production = uuid.UUID(project_id), uuid.UUID(production_id)
    with sessionmaker(engine)() as session, session.begin():
        prod = session.get(Production, production)
        assert prod is not None
        assert prod.current_script_id is not None
        script = prod.current_script_id
        now = utcnow()
        for asset_id, sha in ((A1, "1"), (A2, "2"), (A3, "3")):
            session.add(
                Asset(
                    id=uuid.UUID(asset_id),
                    project_id=project,
                    kind="video",
                    storage_backend="local",
                    storage_key=f"clips/{sha}.mp4",
                    mime="video/mp4",
                    size_bytes=1,
                    sha256=sha * 64,
                    duration_s=10.0,
                    retention="until_published",
                    created_at=now,
                    updated_at=now,
                )
            )
        _add_scene(session, project, script, S1, 0, "Narração um que não muda.", "h1")
        _add_scene(session, project, script, S2, 1, "Narração dois que sai do roteiro.", "h2")
        _render(session, project, production, 1, [(S1, A1, 102), (S2, A2, 111)])
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"
    assert api_client.get(base).json()["document"]["clips"][0]["frame_count"] == 102

    trim = api_client.post(
        f"{base}/ops",
        json={"base_version": 1, "op": {"op": "trim", "clip": "c1", "edge": "end", "delta": -12}},
    )
    assert trim.status_code == 200, trim.text
    drop = api_client.post(
        f"{base}/ops",
        json={"base_version": 1, "op": {"op": "delete", "clip": "c2", "ripple": True}},
    )
    assert drop.status_code == 200, drop.text

    # render novo: S1 continua igual, S2 saiu, S3 entrou
    with sessionmaker(engine)() as session, session.begin():
        _add_scene(session, project, script, S3, 2, "Narração três, nova.", "h3")
        _render(session, project, production, 2, [(S1, A1, 102), (S3, A3, 120)])

    body = api_client.get(base).json()
    clips = body["document"]["clips"]
    assert [c["scene_id"] for c in clips] == [S1, S3]
    assert clips[0]["frame_count"] == 90  # a aparagem de 12 quadros sobreviveu ao render novo
    assert body["document"]["conflicts"] == []  # apagar a cena que já saiu não é conflito
    assert body["version"] >= 2


def test_edits_on_a_locked_scene_that_was_rewritten_become_an_explicit_conflict(
    api_client: TestClient, tmp_path: Path
) -> None:
    """F3-T20 + F3-T03: cena travada nunca é substituída pela reescrita. Antes, o aparo da cena
    travada ia parar na cena nova parecida (casada pela narração), sem aviso."""
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    project, production = uuid.UUID(project_id), uuid.UUID(production_id)
    s4 = str(uuid.UUID(int=4))
    with sessionmaker(engine)() as session, session.begin():
        prod = session.get(Production, production)
        assert prod is not None
        assert prod.current_script_id is not None
        script = prod.current_script_id
        now = utcnow()
        session.add(
            Asset(
                id=uuid.UUID(A1),
                project_id=project,
                kind="video",
                storage_backend="local",
                storage_key="clips/1.mp4",
                mime="video/mp4",
                size_bytes=1,
                sha256="1" * 64,
                duration_s=10.0,
                retention="until_published",
                created_at=now,
                updated_at=now,
            )
        )
        _add_scene(
            session, project, script, S1, 0, "O sono profundo vem nas primeiras horas.", "h1"
        )
        _render(session, project, production, 1, [(S1, A1, 102)])
    with sessionmaker(engine)() as session, session.begin():
        scene = session.get(Scene, uuid.UUID(S1))
        assert scene is not None
        scene.locked = True
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"
    api_client.get(base)
    trim = api_client.post(
        f"{base}/ops",
        json={"base_version": 1, "op": {"op": "trim", "clip": "c1", "edge": "end", "delta": -12}},
    )
    assert trim.status_code == 200, trim.text

    # render novo com a cena reescrita (narração parecida, outro hash) no mesmo lugar
    with sessionmaker(engine)() as session, session.begin():
        _add_scene(
            session,
            project,
            script,
            s4,
            0,
            "O sono profundo vem nas primeiras horas, sempre.",
            "h4",
        )
        _render(session, project, production, 2, [(s4, A1, 102)])

    body = api_client.get(base).json()
    assert body["document"]["conflicts"] == [
        {"code": "scene_locked_changed", "op": "trim", "scene": S1}
    ]
    assert body["document"]["clips"][0]["frame_count"] == 102  # o aparo não foi para a cena nova


def _draft_versions(tmp_path: Path) -> list[tuple[int, bool]]:
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session:
        rows = session.scalars(select(TimelineDraft).order_by(TimelineDraft.version)).all()
        return [(row.version, row.is_current) for row in rows]


def test_get_never_writes_and_the_first_post_stores_the_rebase(
    api_client: TestClient, tmp_path: Path
) -> None:
    """Regressão: o GET criava o rascunho e gravava o rebase (versão nova) como efeito colateral.
    Agora o GET só calcula; a primeira escrita, com a versão que o GET mostrou, grava."""
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    project, production = uuid.UUID(project_id), uuid.UUID(production_id)
    with sessionmaker(engine)() as session, session.begin():
        prod = session.get(Production, production)
        assert prod is not None
        assert prod.current_script_id is not None
        script = prod.current_script_id
        now = utcnow()
        session.add(
            Asset(
                id=uuid.UUID(A1),
                project_id=project,
                kind="video",
                storage_backend="local",
                storage_key="clips/1.mp4",
                mime="video/mp4",
                size_bytes=1,
                sha256="1" * 64,
                duration_s=10.0,
                retention="until_published",
                created_at=now,
                updated_at=now,
            )
        )
        _add_scene(session, project, script, S1, 0, "Narração um que não muda.", "h1")
        _render(session, project, production, 1, [(S1, A1, 102)])
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"

    opened = api_client.get(base).json()
    assert opened["version"] == 1
    assert _draft_versions(tmp_path) == []  # abrir o editor não cria o rascunho

    trim = {"op": "trim", "clip": "c1", "edge": "end", "delta": -12}
    first = api_client.post(f"{base}/ops", json={"base_version": 1, "op": trim})
    assert first.status_code == 200, first.text
    assert _draft_versions(tmp_path) == [(1, True)]

    with sessionmaker(engine)() as session, session.begin():
        _render(session, project, production, 2, [(S1, A1, 102)])
    seen = api_client.get(base).json()
    again = api_client.get(base).json()
    assert seen == again
    assert seen["version"] == 2  # a versão que o rebase vai ter
    assert seen["document"]["clips"][0]["frame_count"] == 90
    assert _draft_versions(tmp_path) == [(1, True)]  # nada gravado pelos GETs

    # o editor que ainda mostra a versão 1 (antes do render novo) é recusado: o documento mudou
    stale = api_client.post(f"{base}/ops", json={"base_version": 1, "op": trim})
    assert stale.status_code == 409
    assert stale.json()["code"] == "timeline.stale"
    assert _draft_versions(tmp_path) == [(1, True)]

    # quem viu o GET manda a versão 2: o rebase é gravado e a edição entra por cima, sem 409
    edited = api_client.post(f"{base}/ops", json={"base_version": 2, "op": trim})
    assert edited.status_code == 200, edited.text
    assert edited.json()["version"] == 2
    assert edited.json()["document"]["clips"][0]["frame_count"] == 78
    assert _draft_versions(tmp_path) == [(1, False), (2, True)]


def _clamped_trim_conflict(api_client: TestClient, tmp_path: Path) -> tuple[str, dict[str, Any]]:
    """Rascunho com um aparo de 10 quadros que não cabe no render novo (conflito `trim_clamped`)."""
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    project, production = uuid.UUID(project_id), uuid.UUID(production_id)
    with sessionmaker(engine)() as session, session.begin():
        prod = session.get(Production, production)
        assert prod is not None
        assert prod.current_script_id is not None
        script = prod.current_script_id
        now = utcnow()
        session.add(
            Asset(
                id=uuid.UUID(A1),
                project_id=project,
                kind="video",
                storage_backend="local",
                storage_key="clips/1.mp4",
                mime="video/mp4",
                size_bytes=1,
                sha256="1" * 64,
                duration_s=10.0,
                retention="until_published",
                created_at=now,
                updated_at=now,
            )
        )
        _add_scene(session, project, script, S1, 0, "Narração um.", "h1")
        _render(session, project, production, 1, [(S1, A1, 102)])
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"
    api_client.get(base)
    api_client.post(
        f"{base}/ops",
        json={"base_version": 1, "op": {"op": "trim", "clip": "c1", "edge": "end", "delta": -10}},
    )

    # o render novo traz a cena com só 5 quadros: o aparo de 10 não cabe
    with sessionmaker(engine)() as session, session.begin():
        _render(session, project, production, 2, [(S1, A1, 5)])
    body = api_client.get(base).json()
    assert [c["code"] for c in body["document"]["conflicts"]] == ["trim_clamped"]
    assert body["document"]["conflicts"][0]["clip"] == "c1"
    return base, body


def test_a_trim_that_no_longer_fits_can_be_applied_up_to_the_limit(
    api_client: TestClient, tmp_path: Path
) -> None:
    base, body = _clamped_trim_conflict(api_client, tmp_path)

    applied = api_client.post(
        f"{base}/actions/apply-conflict", json={"base_version": body["version"], "index": 0}
    )

    assert applied.status_code == 200, applied.text
    doc = applied.json()["document"]
    assert doc["clips"][0]["frame_count"] == 1  # o maior aparo que coube: 5 - 4
    assert doc["conflicts"] == []


def test_applied_conflict_is_undoable_and_keeps_undo_aligned_with_the_log(
    api_client: TestClient, tmp_path: Path
) -> None:
    """Regressão: aplicar o conflito entrava no `base_log` sem entrada de desfazer; o desfazer
    seguinte voltava o documento de outra edição e tirava o aparo do registro."""
    base, body = _clamped_trim_conflict(api_client, tmp_path)
    before = body["document"]
    applied = api_client.post(
        f"{base}/actions/apply-conflict", json={"base_version": body["version"], "index": 0}
    ).json()
    assert applied["can_undo"] is True

    undone = api_client.post(f"{base}/actions/undo", json={"base_version": applied["version"]})

    assert undone.status_code == 200, undone.text
    assert undone.json()["document"] == before  # volta ao conflito ainda pendente
    redone = api_client.post(
        f"{base}/actions/redo", json={"base_version": undone.json()["version"]}
    ).json()
    assert redone["document"] == applied["document"]  # aparo de volta e conflito resolvido
    log = _draft_log(tmp_path)
    assert [op["op"] for op in log][-1] == "trim"
    assert log[-1]["delta"] == -4


def test_applied_conflict_counts_for_autosave(api_client: TestClient, tmp_path: Path) -> None:
    base, body = _clamped_trim_conflict(api_client, tmp_path)
    # o GET não grava o rebase; a primeira escrita grava (aqui, um ajuste de volume qualquer)
    volume = api_client.post(
        f"{base}/ops",
        json={"base_version": body["version"], "op": {"op": "set_audio", "music_volume": 0.3}},
    )
    assert volume.status_code == 200, volume.text
    body = volume.json()
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session, session.begin():
        draft = session.scalar(select(TimelineDraft).where(TimelineDraft.is_current.is_(True)))
        assert draft is not None
        draft.ops_since_version = OPS_PER_VERSION - 1

    applied = api_client.post(
        f"{base}/actions/apply-conflict", json={"base_version": body["version"], "index": 0}
    ).json()

    assert applied["version"] == body["version"] + 1  # a 10ª operação abre versão nova


def _draft_log(tmp_path: Path) -> list[dict[str, Any]]:
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session:
        draft = session.scalar(select(TimelineDraft).where(TimelineDraft.is_current.is_(True)))
        assert draft is not None
        return list(draft.manual_edits["base_log"])


def test_restored_version_keeps_its_edits_through_a_new_render(
    api_client: TestClient, tmp_path: Path
) -> None:
    """Regressão: restaurar gravava `base_log` vazio, e o render seguinte (rebase) descartava as
    edições da versão restaurada, voltando ao documento do render."""
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    project, production = uuid.UUID(project_id), uuid.UUID(production_id)
    with sessionmaker(engine)() as session, session.begin():
        prod = session.get(Production, production)
        assert prod is not None
        assert prod.current_script_id is not None
        script = prod.current_script_id
        now = utcnow()
        session.add(
            Asset(
                id=uuid.UUID(A1),
                project_id=project,
                kind="video",
                storage_backend="local",
                storage_key="clips/1.mp4",
                mime="video/mp4",
                size_bytes=1,
                sha256="1" * 64,
                duration_s=10.0,
                retention="until_published",
                created_at=now,
                updated_at=now,
            )
        )
        _add_scene(session, project, script, S1, 0, "Narração um que não muda.", "h1")
        _render(session, project, production, 1, [(S1, A1, 102)])
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"
    api_client.get(base)
    # dez aparas congelam a versão 1 com as dez no registro; a 11ª fica só na versão 2
    for _ in range(10):
        trimmed = api_client.post(
            f"{base}/ops",
            json={
                "base_version": 1,
                "op": {"op": "trim", "clip": "c1", "edge": "end", "delta": -1},
            },
        )
        assert trimmed.status_code == 200, trimmed.text
    api_client.post(
        f"{base}/ops",
        json={"base_version": 2, "op": {"op": "trim", "clip": "c1", "edge": "end", "delta": -5}},
    )

    restored = api_client.post(f"{base}/versions/1/actions/restore", json={"base_version": 2})
    assert restored.status_code == 200, restored.text
    assert restored.json()["document"]["clips"][0]["frame_count"] == 92

    with sessionmaker(engine)() as session, session.begin():
        _render(session, project, production, 2, [(S1, A1, 102)])

    rebased = api_client.get(base).json()
    assert rebased["document"]["clips"][0]["frame_count"] == 92
