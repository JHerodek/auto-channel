"""Edição que muda o áudio mestre (F3-T19, ADR-019): refaz o mestre, sem re-render de segmentos.

O pedido não leva a mixagem: o job `audio.master` lê o rascunho atual quando roda. A API só decide
se é preciso remontar, comparando a mixagem derivada do documento com a que o mestre já aplica
(`audio_masters.mix_params["edit"]`).
"""

import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.timeline_draft import TimelineDraft
from autochannel.db.models.voiceover import Voiceover
from autochannel.domain.timeline_audio import editor_mix
from tests.integration.api.test_compliance import _project, _seed_review
from tests.integration.api.test_timeline_ops import _seed_render


def _jobs(tmp_path: Path, job_type: str) -> list[Job]:
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session:
        return list(
            session.scalars(select(Job).where(Job.type == job_type).order_by(Job.created_at)).all()
        )


def _open(api_client: TestClient, tmp_path: Path) -> tuple[str, dict[str, Any], str]:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_render(tmp_path, project_id, production_id)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"
    document = api_client.get(base).json()["document"]
    # o GET não grava; a primeira escrita (aqui, descartar avisos, que não mexe na mixagem)
    # grava o rascunho que os testes manipulam no banco
    saved = api_client.post(f"{base}/actions/dismiss-conflicts", json={"base_version": 1})
    assert saved.status_code == 200, saved.text
    return base, document, production_id


def _master_runs(tmp_path: Path, production_id: str) -> None:
    """Simula o `audio.master` concluído: o mestre passa a aplicar a mixagem do rascunho atual."""
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session, session.begin():
        production = uuid.UUID(production_id)
        draft = session.scalar(
            select(TimelineDraft).where(
                TimelineDraft.production_id == production, TimelineDraft.is_current.is_(True)
            )
        )
        assert draft is not None
        base = draft.document["base_scenes"]
        for job in session.scalars(select(Job).where(Job.status == "queued")).all():
            job.status = "succeeded"
        master = session.scalar(select(AudioMaster))
        if master is None:
            prod = session.get(Production, production)
            assert prod is not None
            voiceover = Voiceover(
                project_id=prod.project_id,
                production_id=production,
                script_id=prod.current_script_id,
                provider="fake",
                scene_audio=[],
                word_timings=[],
                created_at=utcnow(),
                updated_at=utcnow(),
            )
            session.add(voiceover)
            session.flush()
            master = AudioMaster(
                project_id=prod.project_id,
                production_id=production,
                variant="long_16x9",
                voiceover_id=voiceover.id,
                created_at=utcnow(),
            )
            session.add(master)
        master.mix_params = {"base_scenes": base, "edit": editor_mix(draft.document, base)}
        previous = master.updated_at or utcnow()
        master.updated_at = previous + timedelta(seconds=1)


def test_audio_edit_enqueues_only_the_master_remix(api_client: TestClient, tmp_path: Path) -> None:
    base, _, _ = _open(api_client, tmp_path)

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
    # o editor só remonta o áudio; o render final é pedido em "Renderizar versão editada"
    assert remix[0].payload["build"] is False
    assert remix[0].payload["variant"] == "long_16x9"
    assert "mix" not in remix[0].payload  # o job lê o rascunho atual quando roda
    assert _jobs(tmp_path, "render.segment") == []  # nenhum segmento de vídeo foi refeito


def test_repeating_the_same_audio_edit_does_not_remix_again(
    api_client: TestClient, tmp_path: Path
) -> None:
    base, _, _ = _open(api_client, tmp_path)
    op = {"op": "set_audio", "duck_ratio": 4}

    api_client.post(f"{base}/ops", json={"base_version": 1, "op": op})
    api_client.post(
        f"{base}/ops", json={"base_version": 1, "op": {"op": "set_audio", "duck_ratio": 4}}
    )

    assert len(_jobs(tmp_path, "audio.master")) == 1


def test_clip_volume_remixes_the_master(api_client: TestClient, tmp_path: Path) -> None:
    base, document, _ = _open(api_client, tmp_path)
    first_clip = document["clips"][0]

    response = api_client.post(
        f"{base}/ops",
        json={
            "base_version": 1,
            "op": {"op": "set_volume", "clip": first_clip["id"], "volume": 0.5},
        },
    )

    assert response.status_code == 200, response.text
    assert len(_jobs(tmp_path, "audio.master")) == 1


def test_text_only_edit_does_not_touch_the_master(api_client: TestClient, tmp_path: Path) -> None:
    base, _, _ = _open(api_client, tmp_path)

    response = api_client.post(
        f"{base}/ops",
        json={
            "base_version": 1,
            "op": {
                "op": "add_text",
                "start_frame": 0,
                "frame_count": 30,
                "text": "Oi",
                "preset": "title",
            },
        },
    )

    assert response.status_code == 200, response.text
    assert _jobs(tmp_path, "audio.master") == []


def test_trim_split_move_and_delete_remake_the_master(
    api_client: TestClient, tmp_path: Path
) -> None:
    """Regressão: só `set_audio`/`set_volume` remixavam; cortes e ordem deixavam a narração
    antiga, e o render final falhava com `render.av_drift` (ou dessincronizava no mover)."""
    base, _, production_id = _open(api_client, tmp_path)
    ops = [
        {"op": "trim", "clip": "c1", "edge": "end", "delta": -12},
        {"op": "split", "clip": "c2", "at_frame": 150},
        {"op": "move", "clip": "c3", "to_index": 0},
        {"op": "delete", "clip": "c1"},
    ]
    for op in ops:
        response = api_client.post(f"{base}/ops", json={"base_version": 1, "op": op})
        assert response.status_code == 200, response.text
        _master_runs(tmp_path, production_id)

    assert len(_jobs(tmp_path, "audio.master")) == len(ops)


def test_undo_redo_back_to_a_mix_already_made_remakes_the_master(
    api_client: TestClient, tmp_path: Path
) -> None:
    """Regressão: desfazer/refazer não remixava, e a chave `audio.master:{produção}:{sha(mix)}`
    prendia o job concluído, então A→B→A nunca voltava ao mestre A."""
    base, _, production_id = _open(api_client, tmp_path)
    _master_runs(tmp_path, production_id)  # mestre A (documento recém-aberto)

    api_client.post(
        f"{base}/ops",
        json={"base_version": 1, "op": {"op": "trim", "clip": "c1", "edge": "end", "delta": -12}},
    )
    _master_runs(tmp_path, production_id)  # mestre B
    undone = api_client.post(f"{base}/actions/undo", json={"base_version": 1})
    assert undone.status_code == 200, undone.text
    _master_runs(tmp_path, production_id)  # mestre A de novo
    redone = api_client.post(f"{base}/actions/redo", json={"base_version": 1})
    assert redone.status_code == 200, redone.text

    jobs = _jobs(tmp_path, "audio.master")
    assert len(jobs) == 3  # B, A e B de novo: cada volta é um job novo
    assert len({job.idempotency_key for job in jobs}) == 3
    assert jobs[-1].status == "queued"


def test_adding_changing_and_removing_a_transition_remakes_the_master(
    api_client: TestClient, tmp_path: Path
) -> None:
    """Regressão: a transição não entrava na mixagem do mestre, então a narração cortava seco
    sob o xfade e mudar a transição não remontava o áudio (crossfade, ADR-019)."""
    base, _, production_id = _open(api_client, tmp_path)
    _master_runs(tmp_path, production_id)
    pair = {"op": "set_transition", "from_clip": "c1", "to_clip": "c2"}
    for change in (
        {"kind": "fade", "frame_count": 10},
        {"kind": "fade", "frame_count": 14},
        {"kind": "none", "frame_count": 0},
    ):
        response = api_client.post(
            f"{base}/ops", json={"base_version": 1, "op": {**pair, **change}}
        )
        assert response.status_code == 200, response.text
        _master_runs(tmp_path, production_id)

    jobs = _jobs(tmp_path, "audio.master")
    assert len(jobs) == 3
    assert all(job.payload["build"] is False for job in jobs)
    assert _jobs(tmp_path, "render.segment") == []


def test_op_that_the_master_cannot_follow_is_refused_before_saving(
    api_client: TestClient, tmp_path: Path
) -> None:
    """A duração é validada já no pedido: uma peça fora da narração da cena é 422."""
    base, _, _ = _open(api_client, tmp_path)
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session, session.begin():
        draft = session.scalar(select(TimelineDraft))
        assert draft is not None
        clips = [dict(clip) for clip in draft.document["clips"]]
        clips[1]["scene_offset"] = 500  # além dos 111 quadros da narração da cena
        draft.document = {**draft.document, "clips": clips}

    response = api_client.post(
        f"{base}/ops",
        json={"base_version": 1, "op": {"op": "trim", "clip": "c1", "edge": "end", "delta": -2}},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "timeline.audio_unplannable"
    assert _jobs(tmp_path, "audio.master") == []
