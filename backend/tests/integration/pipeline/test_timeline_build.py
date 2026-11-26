import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.asset import Asset
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.render import Render
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.timeline_draft import TimelineDraft
from autochannel.db.models.voiceover import Voiceover
from autochannel.db.repositories import projects
from autochannel.domain.timeline_audio import editor_mix
from autochannel.domain.timeline_history import empty_history
from autochannel.domain.timeline_ops import apply_op
from autochannel.jobs.errors import DeferredError, PermanentError
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import timeline as timeline_job
from autochannel.pipeline.timeline_mix import master_base_scenes

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
# fronteiras medidas do áudio mestre (fps 30): quadros 0, 102, 213, 300
BOUNDARIES = [(0.0, 3.4), (3.4, 7.1), (7.1, 10.0)]


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "timeline.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def _setup(
    factory: async_sessionmaker[AsyncSession], *, last_clip_kind: str = "video"
) -> tuple[uuid.UUID, uuid.UUID]:
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        production_id, script_id = uuid.uuid4(), uuid.uuid4()
        session.add(
            Production(
                id=production_id,
                project_id=project.id,
                working_title="Sono",
                status="PRODUCING",
                target_duration_s=10.0,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        session.add(
            Script(
                id=script_id,
                project_id=project.id,
                production_id=production_id,
                version=1,
                kind="long",
                content={},
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        scene_ids: list[uuid.UUID] = []
        for position in range(len(BOUNDARIES)):
            clip = Asset(
                id=uuid.uuid4(),
                project_id=project.id,
                kind=last_clip_kind if position == len(BOUNDARIES) - 1 else "video",
                storage_key=f"clips/{position}",
                mime="video/mp4",
                size_bytes=1,
                sha256=f"{position}" * 64,
                duration_s=5.0,
                retention="until_published",
                created_at=NOW,
                updated_at=NOW,
            )
            session.add(clip)
            await session.flush()
            scene_id = uuid.uuid4()
            scene_ids.append(scene_id)
            session.add(
                Scene(
                    id=scene_id,
                    project_id=project.id,
                    script_id=script_id,
                    position=position,
                    section="body",
                    narration_text="Uma narração suficientemente longa.",
                    target_duration_s=3.0,
                    resolved_asset_id=clip.id,
                    content_hash="x",
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
        await session.flush()
        voiceover = Voiceover(
            id=uuid.uuid4(),
            project_id=project.id,
            production_id=production_id,
            script_id=script_id,
            provider="fake",
            scene_audio=[],
            word_timings=[],
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(voiceover)
        await session.flush()
        audio = Asset(
            id=uuid.uuid4(),
            project_id=project.id,
            kind="audio",
            storage_key="audio/master.wav",
            mime="audio/wav",
            size_bytes=1,
            sha256="f" * 64,
            duration_s=10.0,
            retention="permanent",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(audio)
        await session.flush()
        session.add(
            AudioMaster(
                project_id=project.id,
                production_id=production_id,
                variant="long_16x9",
                voiceover_id=voiceover.id,
                asset_id=audio.id,
                duration_s=10.0,
                scene_boundaries=[
                    {"scene_id": str(scene_id), "start_s": start, "end_s": end}
                    for scene_id, (start, end) in zip(scene_ids, BOUNDARIES, strict=True)
                ],
                created_at=NOW,
                updated_at=NOW,
            )
        )
        production = await session.get(Production, production_id)
        assert production is not None
        production.current_script_id = script_id
        await session.commit()
        return project.id, production_id


def _ctx(
    factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID, root: Path
) -> JobContext:
    return JobContext(
        uuid.uuid4(),
        "timeline.build",
        "test",
        factory,
        project_id=project_id,
        storage_root=root / "storage",
    )


async def test_build_freezes_a_timeline_on_the_measured_grid(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)

    result = await timeline_job.build_timeline(
        _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
    )

    assert result["scenes"] == 3
    assert result["total_frames"] == 300
    async with factory() as session:
        render = await session.scalar(select(Render))
        segments = await session.scalar(
            select(func.count()).select_from(Job).where(Job.type == "render.segment")
        )
    assert render is not None
    assert render.status == "pending"
    assert render.version == 1
    counts = [scene["frame_count"] for scene in render.timeline["scenes"]]
    assert counts == [102, 111, 87]
    assert sum(counts) == render.timeline["total_frames"] == 300
    assert len(render.timeline_hash) == 64
    assert segments == 3


async def test_image_clip_gets_ken_burns_motion(engine: AsyncEngine, tmp_path: Path) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory, last_clip_kind="image")

    await timeline_job.build_timeline(
        _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
    )

    async with factory() as session:
        render = await session.scalar(select(Render))
    assert render is not None
    motions = [scene["clip"]["motion"] for scene in render.timeline["scenes"]]
    assert motions == ["fit", "fit", "ken_burns"]


async def _draft_for(
    factory: async_sessionmaker[AsyncSession],
    project_id: uuid.UUID,
    production_id: uuid.UUID,
    frames: list[int],
    *,
    texts: list[dict[str, object]] | None = None,
    follow_audio: bool = True,
) -> uuid.UUID:
    """Rascunho com os três clipes do roteiro, com as durações `frames` (como o editor deixaria).

    Com `follow_audio`, o áudio mestre já foi remontado para o rascunho (ADR-019), como o
    `audio.master` deixaria depois da edição."""
    async with factory() as session:
        production = await session.get(Production, production_id)
        assert production is not None
        assert production.current_script_id is not None
        scenes = (
            (
                await session.execute(
                    select(Scene)
                    .where(Scene.script_id == production.current_script_id)
                    .order_by(Scene.position)
                )
            )
            .scalars()
            .all()
        )
        clips: list[dict[str, object]] = []
        start = 0
        for index, (scene, count) in enumerate(zip(scenes, frames, strict=True)):
            clips.append(
                {
                    "id": f"c{index + 1}",
                    "scene_id": str(scene.id),
                    "asset_id": str(scene.resolved_asset_id),
                    "start_frame": start,
                    "in_frame": 0,
                    "frame_count": count,
                    "volume": 1.0,
                    "source_frames": None,
                }
            )
            start += count
        draft_id = uuid.uuid4()
        session.add(
            TimelineDraft(
                id=draft_id,
                project_id=project_id,
                production_id=production_id,
                variant="long_16x9",
                version=1,
                is_current=True,
                document={
                    "version": 2,
                    "variant": "long_16x9",
                    "fps": 30,
                    "clips": clips,
                    "texts": texts or [],
                    "transitions": [],
                    "audio": {"master_asset_id": "", "music_volume": 0.25},
                },
                manual_edits=empty_history(),
                ops_since_version=0,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.commit()
    if follow_audio:
        await _master_follows(factory, draft_id)
    return draft_id


async def _master_follows(factory: async_sessionmaker[AsyncSession], draft_id: uuid.UUID) -> None:
    """Grava no mestre a mixagem do rascunho, como o `audio.master` faria depois da edição."""
    async with factory() as session:
        draft = await session.get(TimelineDraft, draft_id)
        master = await session.scalar(select(AudioMaster))
        assert draft is not None
        assert master is not None
        base = master_base_scenes(master, 30)
        assert base is not None
        master.mix_params = {"base_scenes": base, "edit": editor_mix(draft.document, base)}
        master.duration_s = sum(int(c["frame_count"]) for c in draft.document["clips"]) / 30
        await session.commit()


async def test_build_from_a_draft_freezes_the_edited_clips_and_links_the_draft(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    draft_id = await _draft_for(factory, project_id, production_id, [90, 111, 87])

    await timeline_job.build_timeline(
        _ctx(factory, project_id, tmp_path),
        {"production_id": str(production_id), "draft_id": str(draft_id)},
    )

    async with factory() as session:
        render = await session.scalar(select(Render))
    assert render is not None
    assert render.timeline_draft_id == draft_id
    assert [scene["frame_count"] for scene in render.timeline["scenes"]] == [90, 111, 87]
    assert render.timeline["total_frames"] == 288


async def test_render_is_a_frozen_copy_that_later_draft_edits_do_not_change(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    draft_id = await _draft_for(factory, project_id, production_id, [90, 111, 87])
    await timeline_job.build_timeline(
        _ctx(factory, project_id, tmp_path),
        {"production_id": str(production_id), "draft_id": str(draft_id)},
    )

    async with factory() as session:
        draft = await session.get(TimelineDraft, draft_id)
        assert draft is not None
        edited = {**draft.document, "clips": [{**draft.document["clips"][0], "frame_count": 40}]}
        draft.document = edited
        await session.commit()

    async with factory() as session:
        render = await session.scalar(select(Render))
    assert render is not None
    assert [scene["frame_count"] for scene in render.timeline["scenes"]] == [90, 111, 87]


async def test_text_from_the_draft_reaches_the_render_timeline(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    """Texto do editor não é mais recusado: vai para o render, que o desenha (F3-T12)."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    draft_id = await _draft_for(
        factory,
        project_id,
        production_id,
        [102, 111, 87],
        texts=[
            {
                "id": "t1",
                "text": "3 ALIMENTOS",
                "start_frame": 0,
                "frame_count": 30,
                "preset": "title",
            }
        ],
    )

    await timeline_job.build_timeline(
        _ctx(factory, project_id, tmp_path),
        {"production_id": str(production_id), "draft_id": str(draft_id)},
    )

    async with factory() as session:
        render = await session.scalar(select(Render))
    assert render is not None
    assert render.timeline["texts"] == [
        {"id": "t1", "start_frame": 0, "frame_count": 30, "text": "3 ALIMENTOS", "preset": "title"}
    ]


async def test_unknown_draft_is_refused(engine: AsyncEngine, tmp_path: Path) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)

    with pytest.raises(PermanentError) as missing:
        await timeline_job.build_timeline(
            _ctx(factory, project_id, tmp_path),
            {"production_id": str(production_id), "draft_id": str(uuid.uuid4())},
        )

    assert missing.value.code == "timeline.draft_not_found"


async def test_range_render_keeps_only_the_range_and_cuts_the_audio(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    """Trecho de 4 s (F3-T21): render de variante `range`, 120 quadros, áudio cortado."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    draft_id = await _draft_for(
        factory, project_id, production_id, [90, 111, 99]
    )  # 300 quadros = mestre de 10 s

    await timeline_job.build_timeline(
        _ctx(factory, project_id, tmp_path),
        {
            "production_id": str(production_id),
            "draft_id": str(draft_id),
            "range": {"start_frame": 90, "end_frame": 210},
        },
    )

    async with factory() as session:
        render = await session.scalar(select(Render).where(Render.variant == "range"))
    assert render is not None
    assert render.timeline["total_frames"] == 120
    # clipes de 90, 111 e 87: o trecho 90-210 pega 111 do meio e 9 do último
    assert [scene["frame_count"] for scene in render.timeline["scenes"]] == [111, 9]
    assert render.timeline["video_cut"] is None  # sem transição na borda não há corte de vídeo
    assert render.timeline["audio"]["cut_start_s"] == 3.0
    assert render.timeline["audio"]["cut_duration_s"] == 4.0
    assert render.timeline_draft_id is None  # o rascunho transitório não fica ligado ao render


async def test_range_is_refused_when_the_draft_and_the_audio_differ(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    """Rascunho de 288 quadros com mestre de 10 s (300): o trecho não monta com áudio deslocado."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    draft_id = await _draft_for(
        factory, project_id, production_id, [90, 111, 87], follow_audio=False
    )

    with pytest.raises(PermanentError) as error:
        await timeline_job.build_timeline(
            _ctx(factory, project_id, tmp_path),
            {
                "production_id": str(production_id),
                "draft_id": str(draft_id),
                "range": {"start_frame": 90, "end_frame": 210},
            },
        )
    assert error.value.code == "timeline.audio_mismatch"
    # a falha fica registrada: o editor vê o trecho como falho, não como o anterior pronto
    async with factory() as session:
        failed = await session.scalar(
            select(Render).where(Render.variant == "range", Render.status == "failed")
        )
    assert failed is not None


async def test_range_is_refused_when_the_draft_changed_after_the_request(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    """O pedido do trecho traz a versão do rascunho; se o editor mudou depois, o job recusa."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    draft_id = await _draft_for(factory, project_id, production_id, [90, 111, 99])

    with pytest.raises(PermanentError) as error:
        await timeline_job.build_timeline(
            _ctx(factory, project_id, tmp_path),
            {
                "production_id": str(production_id),
                "draft_id": str(draft_id),
                "draft_version": 999,
                "range": {"start_frame": 90, "end_frame": 210},
            },
        )
    assert error.value.code == "timeline.draft_changed"


async def test_trimming_the_start_of_a_clip_does_not_move_the_scene_timeline(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    """Aparar o início de um clipe no editor muda o ponto na fonte, não a posição na cena: o
    render final não pode deslocar legendas nem zoom (regressão corrigida em F3-T21)."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    draft_id = await _draft_for(factory, project_id, production_id, [90, 111, 87])
    async with factory() as session:
        draft = await session.get(TimelineDraft, draft_id)
        assert draft is not None
        document = dict(draft.document)
        first = dict(document["clips"][0])
        first["in_frame"] = 30  # aparado no início, a duração na timeline fica
        document["clips"] = [first, *document["clips"][1:]]
        draft.document = document
        await session.commit()

    await timeline_job.build_timeline(
        _ctx(factory, project_id, tmp_path),
        {"production_id": str(production_id), "draft_id": str(draft_id)},
    )

    async with factory() as session:
        render = await session.scalar(select(Render).where(Render.variant == "long_16x9"))
    assert render is not None
    clip = render.timeline["scenes"][0]["clip"]
    assert clip["head_frames"] == 0
    assert clip["zoom_total_frames"] is None
    assert clip["in_s"] == 1.0  # o ponto na fonte, 30 quadros a 30 fps


async def test_final_build_without_draft_id_uses_the_current_editor_draft(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    """Regressão (ADR-019): o render final (re-render de cena, pipeline) ignorava o rascunho, e
    cortes, textos e ordem do editor não chegavam ao MP4."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    draft_id = await _draft_for(factory, project_id, production_id, [90, 111, 99])

    await timeline_job.build_timeline(
        _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
    )

    async with factory() as session:
        render = await session.scalar(select(Render))
    assert render is not None
    assert render.timeline_draft_id == draft_id
    assert [scene["frame_count"] for scene in render.timeline["scenes"]] == [90, 111, 99]


async def test_final_build_remakes_the_master_before_using_an_edited_draft(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    """Rascunho aparado com o mestre ainda da narração inteira: o job não monta com áudio
    deslocado; pede o `audio.master`, que monta de novo quando terminar."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    await _draft_for(factory, project_id, production_id, [90, 111, 87], follow_audio=False)

    result = await timeline_job.build_timeline(
        _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
    )

    assert result == {"deferred": "audio.master"}
    async with factory() as session:
        renders = await session.scalar(select(func.count()).select_from(Render))
        audio = (await session.scalars(select(Job).where(Job.type == "audio.master"))).all()
    assert renders == 0
    assert [job.payload["build"] for job in audio] == [True]


async def test_split_second_half_continues_captions_and_zoom_in_the_final(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    """Regressão: a 2ª metade de uma divisão repetia as legendas do início da cena e o Ken Burns
    recomeçava o zoom."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory, last_clip_kind="image")
    draft_id = await _draft_for(factory, project_id, production_id, [102, 111, 87])
    async with factory() as session:
        draft = await session.get(TimelineDraft, draft_id)
        assert draft is not None
        document, _ = apply_op(draft.document, {"op": "split", "clip": "c3", "at_frame": 243})
        draft.document = document
        await session.commit()
    await _master_follows(factory, draft_id)

    await timeline_job.build_timeline(
        _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
    )

    async with factory() as session:
        render = await session.scalar(select(Render))
    assert render is not None
    clips = [scene["clip"] for scene in render.timeline["scenes"]]
    assert [clip["head_frames"] for clip in clips] == [0, 0, 0, 30]
    assert [clip["zoom_total_frames"] for clip in clips[2:]] == [87, 87]


async def test_stale_draft_waits_for_the_rebase_and_the_final_comes_from_the_script(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    draft_id = await _draft_for(factory, project_id, production_id, [90, 111, 99])
    async with factory() as session:
        draft = await session.get(TimelineDraft, draft_id)
        assert draft is not None
        draft.document = {**draft.document, "base_scenes": [["outra", 10]]}
        await session.commit()

    await timeline_job.build_timeline(
        _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
    )

    async with factory() as session:
        render = await session.scalar(select(Render))
    assert render is not None
    assert render.timeline_draft_id is None
    assert [scene["frame_count"] for scene in render.timeline["scenes"]] == [102, 111, 87]


async def test_range_waits_while_the_master_is_being_remade(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    """O trecho tem prioridade maior que a remontagem do áudio: espera, não falha nem monta com
    o áudio antigo."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    draft_id = await _draft_for(
        factory, project_id, production_id, [90, 111, 99], follow_audio=False
    )
    async with factory() as session:
        session.add(
            Job(
                project_id=project_id,
                type="audio.master",
                payload={"production_id": str(production_id)},
                status="queued",
                priority=100,
                run_after=NOW,
                attempts=0,
                max_attempts=3,
                required_capability="ffmpeg",
            )
        )
        await session.commit()

    with pytest.raises(DeferredError) as error:
        await timeline_job.build_timeline(
            _ctx(factory, project_id, tmp_path),
            {
                "production_id": str(production_id),
                "draft_id": str(draft_id),
                "range": {"start_frame": 90, "end_frame": 210},
            },
        )
    assert error.value.code == "timeline.audio_pending"


async def test_range_with_a_text_the_render_refuses_fails_for_good_and_is_recorded(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    """Texto vazio gravado no rascunho: o trecho falha de vez (sem retry) e fica `failed`, em vez
    de o editor mostrar o trecho anterior como pronto."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    draft_id = await _draft_for(
        factory,
        project_id,
        production_id,
        [90, 111, 99],
        texts=[{"id": "t1", "text": "", "start_frame": 100, "frame_count": 30, "preset": "title"}],
    )

    with pytest.raises(PermanentError) as error:
        await timeline_job.build_timeline(
            _ctx(factory, project_id, tmp_path),
            {
                "production_id": str(production_id),
                "draft_id": str(draft_id),
                "range": {"start_frame": 90, "end_frame": 210},
            },
        )

    assert error.value.code == "timeline.invalid_document"
    async with factory() as session:
        failed = await session.scalar(
            select(Render).where(Render.variant == "range", Render.status == "failed")
        )
    assert failed is not None
