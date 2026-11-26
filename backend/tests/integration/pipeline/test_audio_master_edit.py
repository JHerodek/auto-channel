"""O áudio mestre segue o rascunho do editor (ADR-019): cortes, ordem e duração.

Narração de 3 cenas (1,0 s, 1,5 s e 0,5 s: 30, 45 e 15 quadros). O editor apara, move, divide e
exclui; o mestre é remontado por peça e tem exatamente os quadros da timeline editada.
"""

import itertools
import uuid
from array import array
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.integration.pipeline.test_audio_master_job import (
    NOW,
    _ctx,
    _setup,
    engine,  # noqa: F401 (fixture)
)

from autochannel.db.models.asset import Asset
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.timeline_draft import TimelineDraft
from autochannel.db.models.voiceover import Voiceover
from autochannel.domain.timeline_doc import total_frames
from autochannel.domain.timeline_history import empty_history
from autochannel.domain.timeline_ops import apply_op
from autochannel.pipeline import audio_master as audio_job
from autochannel.render.ffmpeg.run import ffprobe_json, run_checked
from autochannel.storage.local import LocalStorage

FRAMES = [30, 45, 15]


async def _draft(
    factory: async_sessionmaker[AsyncSession],
    project_id: uuid.UUID,
    production_id: uuid.UUID,
    ops: list[dict[str, Any]],
) -> dict[str, Any]:
    async with factory() as session:
        voiceover = await session.scalar(select(Voiceover))
        assert voiceover is not None
        scene_ids = [str(entry["scene_id"]) for entry in voiceover.scene_audio]
        clips, start = [], 0
        for index, (scene_id, count) in enumerate(zip(scene_ids, FRAMES, strict=True)):
            clips.append(
                {
                    "id": f"c{index + 1}",
                    "scene_id": scene_id,
                    "asset_id": str(uuid.uuid4()),
                    "start_frame": start,
                    "in_frame": 0,
                    "frame_count": count,
                    "volume": 1.0,
                    "source_frames": None,
                    "scene_frames": count,
                    "scene_offset": 0,
                }
            )
            start += count
        document: dict[str, Any] = {
            "version": 2,
            "variant": "long_16x9",
            "fps": 30,
            "clips": clips,
            "texts": [],
            "transitions": [],
            "audio": {"master_asset_id": "", "music_volume": 0.25},
            "base_scenes": [[s, c] for s, c in zip(scene_ids, FRAMES, strict=True)],
        }
        for op in ops:
            document, _ = apply_op(document, op)
        session.add(
            TimelineDraft(
                project_id=project_id,
                production_id=production_id,
                variant="long_16x9",
                version=1,
                is_current=True,
                document=document,
                manual_edits=empty_history(),
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.commit()
        return document


async def _master(factory: async_sessionmaker[AsyncSession]) -> AudioMaster:
    async with factory() as session:
        master: AudioMaster | None = await session.scalar(select(AudioMaster))
    assert master is not None
    return master


async def test_trim_move_split_and_delete_rebuild_the_master_with_the_timeline_frames(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _setup(factory, tmp_path)
    document = await _draft(
        factory,
        project_id,
        production_id,
        [
            {"op": "trim", "clip": "c1", "edge": "start", "delta": 6},  # c1: 24 quadros
            {"op": "move", "clip": "c3", "to_index": 0},  # ordem c3, c1, c2
            {"op": "split", "clip": "c2", "at_frame": 59},  # c2 em 20 + 25
            {"op": "delete", "clip": "c4"},  # sai a 2ª metade de c2
            {"op": "trim", "clip": "c3", "edge": "end", "delta": 9},  # 6 quadros sem narração
        ],
    )
    expected = [(c["id"], c["frame_count"]) for c in document["clips"]]
    assert expected == [("c3", 24), ("c1", 24), ("c2", 20)]

    result = await audio_job.build_audio_master(
        _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
    )

    assert result["edited"] is True
    master = await _master(factory)
    # vídeo = áudio: o mestre tem exatamente os quadros da timeline editada
    assert round(master.duration_s * 30) == total_frames(document) == 68
    assert [(b["clip_id"], b["frame_count"]) for b in master.scene_boundaries] == expected
    assert [b["start_frame"] for b in master.scene_boundaries] == [0, 24, 48]
    assert master.mix_params["edit"]["pieces"][1]["offset_frames"] == 6
    assert master.asset_id is not None
    async with factory() as session:
        asset = await session.get(Asset, master.asset_id)
    assert asset is not None
    probe = await ffprobe_json(LocalStorage(tmp_path / "storage").local_path(asset.storage_key))
    stream = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    assert abs(float(stream["duration"]) - 68 / 30) <= 1 / 30


async def test_unedited_draft_keeps_the_base_master(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _setup(factory, tmp_path)
    await _draft(factory, project_id, production_id, [])

    result = await audio_job.build_audio_master(
        _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
    )

    assert result["edited"] is False
    master = await _master(factory)
    assert master.mix_params["edit"]["pieces"] is None
    assert [b["frame_count"] for b in master.scene_boundaries] == FRAMES


async def test_stale_draft_does_not_drive_the_master(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
) -> None:
    """Rascunho de uma narração anterior (outras durações): o mestre sai da narração atual e o
    editor faz o *rebase*; cortar a narração nova pelos quadros velhos dessincronizaria."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _setup(factory, tmp_path)
    await _draft(factory, project_id, production_id, [{"op": "move", "clip": "c3", "to_index": 0}])
    async with factory() as session:
        draft = await session.scalar(select(TimelineDraft))
        assert draft is not None
        draft.document = {
            **draft.document,
            "base_scenes": [[s, c + 3] for s, c in draft.document["base_scenes"]],
        }
        await session.commit()

    result = await audio_job.build_audio_master(
        _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
    )

    assert result["edited"] is False
    master = await _master(factory)
    assert master.mix_params["edit"] is None


async def _master_samples(factory: async_sessionmaker[AsyncSession], root: Path) -> list[int]:
    """Amostras do mestre (mono, 16 bits, 48 kHz), decodificadas pelo FFmpeg fixado."""
    master = await _master(factory)
    assert master.asset_id is not None
    async with factory() as session:
        asset = await session.get(Asset, master.asset_id)
    assert asset is not None
    flac = LocalStorage(root / "storage").local_path(asset.storage_key)
    raw = root / "master.raw"
    await run_checked(
        [
            *("-hide_banner", "-loglevel", "error", "-y", "-i", str(flac), "-ac", "1"),
            *("-ar", "48000", "-f", "s16le", "-c:a", "pcm_s16le", str(raw)),
        ],
        timeout_s=60,
    )
    samples = array("h")
    samples.frombytes(raw.read_bytes())
    return list(samples)


def _largest_jump(samples: list[int], center: int, radius: int) -> int:
    window = samples[center - radius : center + radius]
    return max(abs(b - a) for a, b in itertools.pairwise(window))


async def test_transition_crossfades_the_narration_without_changing_the_duration(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
) -> None:
    """Regressão: com transição (xfade) entre dois clipes, a narração cortava seco e o tom
    saltava na junção. c2 (350 Hz) aparado em 43 quadros termina a 2/3 do ciclo; c3 (400 Hz)
    começa na fase 0. Com crossfade de 6 quadros a onda segue contínua na junção."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _setup(factory, tmp_path)
    document = await _draft(
        factory,
        project_id,
        production_id,
        [
            {"op": "trim", "clip": "c2", "edge": "end", "delta": -2},
            {
                "op": "set_transition",
                "from_clip": "c2",
                "to_clip": "c3",
                "kind": "fade",
                "frame_count": 6,
            },
        ],
    )
    assert [c["frame_count"] for c in document["clips"]] == [30, 43, 15]

    await audio_job.build_audio_master(
        _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
    )

    master = await _master(factory)
    # vídeo = áudio (ADR-004): a sobreposição não come quadros do mestre
    assert [b["frame_count"] for b in master.scene_boundaries] == [30, 43, 15]
    assert round(master.duration_s * 30) == total_frames(document) == 88
    samples = await _master_samples(factory, tmp_path)
    assert abs(len(samples) - 88 * 1600) <= 1600  # ±1 quadro
    peak = max(abs(value) for value in samples)
    junction = 73 * 1600  # fim de c2: quadro 73
    # um tom de 400 Hz varia no máximo ~5% do pico entre amostras; o corte seco saltava ~85%
    assert _largest_jump(samples, junction, 4800) < 0.15 * peak
    assert master.mix_params["edit"]["crossfades"] == [0, 6]
    assert master.mix_params["crossfade"] == {"curve": "tri", "align": "center"}


async def test_changing_the_transition_changes_the_master_hash(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _setup(factory, tmp_path)
    await _draft(factory, project_id, production_id, [])
    ctx = _ctx(factory, project_id, tmp_path)
    await audio_job.build_audio_master(ctx, {"production_id": str(production_id)})
    plain = (await _master(factory)).content_hash

    async with factory() as session:
        draft = await session.scalar(select(TimelineDraft))
        assert draft is not None
        draft.document, _ = apply_op(
            draft.document,
            {
                "op": "set_transition",
                "from_clip": "c1",
                "to_clip": "c2",
                "kind": "fade",
                "frame_count": 10,
            },
        )
        await session.commit()
    result = await audio_job.build_audio_master(ctx, {"production_id": str(production_id)})

    assert result["cached"] is False
    master = await _master(factory)
    assert master.content_hash != plain
    assert [b["frame_count"] for b in master.scene_boundaries] == FRAMES
