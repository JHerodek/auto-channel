"""Re-render incremental (F3-T02): só o que mudou volta para a fila de render.

Os segmentos "prontos" são simulados com o mesmo `scene_digest` do job, para não rodar o FFmpeg.
"""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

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
from autochannel.db.models.render_segment import RenderSegment
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.voiceover import Voiceover
from autochannel.db.repositories import projects
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import timeline as timeline_job
from autochannel.render.captions import caption_style_from_brand
from autochannel.render.diff import scene_digest
from autochannel.render.profile import RenderProfile, variant_size
from autochannel.render.timeline import Timeline

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
BOUNDARIES = [(0.0, 3.0), (3.0, 6.0), (6.0, 9.0)]
WORDS = ["Uma", "frase", "clara", "para", "cada", "cena"]


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "incremental.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def _setup(
    factory: async_sessionmaker[AsyncSession],
) -> tuple[uuid.UUID, uuid.UUID, list[uuid.UUID]]:
    """Produção com um Short de 3 cenas, narração com palavras e áudio mestre medido."""
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        production = Production(
            project_id=project.id,
            working_title="Sono",
            status="SCRIPT_REVIEW",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(production)
        await session.flush()
        script = Script(
            project_id=project.id,
            production_id=production.id,
            version=1,
            kind="short",
            content={},
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(script)
        await session.flush()
        scene_ids: list[uuid.UUID] = []
        clips: list[Asset] = []
        for position in range(len(BOUNDARIES)):
            clip = Asset(
                id=uuid.uuid4(),
                project_id=project.id,
                kind="video",
                storage_key=f"clips/{position}",
                mime="video/mp4",
                size_bytes=1,
                sha256=f"{position + 1}" * 64,
                duration_s=5.0,
                retention="until_published",
                created_at=NOW,
                updated_at=NOW,
            )
            session.add(clip)
            await session.flush()
            clips.append(clip)
            scene_id = uuid.uuid4()
            scene_ids.append(scene_id)
            session.add(
                Scene(
                    id=scene_id,
                    project_id=project.id,
                    script_id=script.id,
                    position=position,
                    section="body",
                    narration_text="Uma frase clara.",
                    target_duration_s=3.0,
                    resolved_asset_id=clip.id,
                    content_hash="x",
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
        rows = [
            {
                "w": word,
                "start": (index % 2) * 1.5,  # tempos locais à cena, como na narração
                "end": (index % 2) * 1.5 + 1.0,
                "scene": str(scene_ids[index // 2]),
            }
            for index, word in enumerate(WORDS)
        ]
        voiceover = Voiceover(
            id=uuid.uuid4(),
            project_id=project.id,
            production_id=production.id,
            script_id=script.id,
            provider="fake",
            scene_audio=[],
            word_timings=rows,
            created_at=NOW,
            updated_at=NOW,
        )
        audio = Asset(
            id=uuid.uuid4(),
            project_id=project.id,
            kind="audio",
            storage_key="audio/master.flac",
            mime="audio/flac",
            size_bytes=1,
            sha256="f" * 64,
            duration_s=9.0,
            retention="permanent",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add_all([voiceover, audio])
        await session.flush()
        session.add(
            AudioMaster(
                project_id=project.id,
                production_id=production.id,
                variant="short_9x16",
                voiceover_id=voiceover.id,
                asset_id=audio.id,
                duration_s=9.0,
                scene_boundaries=[
                    {"scene_id": str(sid), "start_s": start, "end_s": end}
                    for sid, (start, end) in zip(scene_ids, BOUNDARIES, strict=True)
                ],
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.commit()
        return project.id, production.id, scene_ids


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


async def _build(
    factory: async_sessionmaker[AsyncSession],
    project_id: uuid.UUID,
    production_id: uuid.UUID,
    root: Path,
) -> dict[str, Any]:
    return await timeline_job.build_timeline(
        _ctx(factory, project_id, root),
        {"production_id": str(production_id), "variant": "short_9x16"},
    )


async def _segment_jobs(factory: async_sessionmaker[AsyncSession]) -> int:
    async with factory() as session:
        return int(
            await session.scalar(
                select(func.count()).select_from(Job).where(Job.type == "render.segment")
            )
            or 0
        )


async def _finish_render(factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID) -> None:
    """Simula os segmentos prontos: um `RenderSegment` done por cena, com o hash do job."""
    async with factory() as session:
        render = await session.scalar(select(Render).order_by(Render.version.desc()).limit(1))
        assert render is not None
        timeline = Timeline.model_validate(render.timeline)
        profile = RenderProfile(width=720, height=1280, fps=30)
        assert (profile.width, profile.height) == variant_size("short_9x16")
        style = caption_style_from_brand(None, None)
        for entry in timeline.scenes:
            asset = await session.get(Asset, entry.clip.asset_id)
            assert asset is not None
            digest = scene_digest(
                entry,
                profile,
                asset.sha256,
                caption_style=style,
                vertical_mode="blur_bg",
            )
            session.add(
                RenderSegment(
                    project_id=project_id,
                    render_id=render.id,
                    kind="scene",
                    scene_id=entry.scene_id,
                    position=entry.index,
                    frame_count=entry.frame_count,
                    segment_hash=digest,
                    asset_id=asset.id,
                    status="done",
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
        await session.commit()


async def test_repeating_the_build_renders_nothing_and_one_edit_renders_one_scene(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, scene_ids = await _setup(factory)

    first = await _build(factory, project_id, production_id, tmp_path)
    assert first["to_render"] == 3
    assert await _segment_jobs(factory) == 3
    await _finish_render(factory, project_id)

    repeated = await _build(factory, project_id, production_id, tmp_path)
    assert repeated["to_render"] == 0
    assert await _segment_jobs(factory) == 3  # nenhum job novo

    async with factory() as session:
        voiceover = await session.scalar(select(Voiceover))
        assert voiceover is not None
        rows = [dict(row) for row in voiceover.word_timings]
        for row in rows:
            if row["scene"] == str(scene_ids[1]):
                row["w"] = "outra"
        voiceover.word_timings = rows
        await session.commit()

    edited = await _build(factory, project_id, production_id, tmp_path)
    assert edited["to_render"] == 1
    assert await _segment_jobs(factory) == 4


async def test_segment_with_deleted_asset_is_not_cache(engine: AsyncEngine, tmp_path: Path) -> None:
    from autochannel.db.repositories.render_segments import known_segment_assets

    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _setup(factory)
    await _build(factory, project_id, production_id, tmp_path)
    await _finish_render(factory, project_id)

    async with factory() as session:
        asset = await session.scalar(select(Asset).where(Asset.storage_key == "clips/0"))
        assert asset is not None
        await session.delete(asset)
        await session.commit()
    async with factory() as session:
        known = await known_segment_assets(session, project_id)
    # o segmento da cena 0 perdeu o asset (limpeza): sai do cache
    assert len(known) == 2


async def test_segment_with_asset_of_another_project_is_not_cache(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    from autochannel.db.repositories.render_segments import known_segment_assets

    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _setup(factory)
    await _build(factory, project_id, production_id, tmp_path)
    await _finish_render(factory, project_id)

    async with factory() as session:
        other = await projects.create(session, {"name": "Outro", "slug": "outro"})
        asset = await session.scalar(select(Asset).where(Asset.storage_key == "clips/0"))
        assert asset is not None
        asset.project_id = other.id  # o segmento aponta para um asset de outro projeto
        await session.commit()
    async with factory() as session:
        known = await known_segment_assets(session, project_id)

    assert len(known) == 2
