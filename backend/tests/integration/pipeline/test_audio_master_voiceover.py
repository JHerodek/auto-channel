"""O mestre do vídeo longo usa a narração do roteiro longo, mesmo com a do Short na produção."""

import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker
from tests.integration.pipeline.test_audio_master_job import (
    NOW,
    _ctx,
    _setup,
    _tone,
    engine,  # noqa: F401 (fixture)
)

from autochannel.db.models.asset import Asset
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.script import Script
from autochannel.db.models.voiceover import Voiceover
from autochannel.pipeline import audio_master as audio_job


async def test_long_master_ignores_the_short_voiceover_of_the_same_production(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
) -> None:
    """Regressão: a busca era só por `production_id`; com a narração do Short gravada antes, o
    mestre 16:9 saía da narração do Short (1 cena de 2 s em vez das 3 cenas do roteiro longo)."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _setup(factory, tmp_path)
    async with factory() as session:
        long_voiceover = await session.scalar(select(Voiceover))
        assert long_voiceover is not None
        long_fields = {
            "script_id": long_voiceover.script_id,
            "scene_audio": list(long_voiceover.scene_audio),
        }
        await session.delete(long_voiceover)
        await session.flush()
        short_script = Script(
            id=uuid.uuid4(),
            project_id=project_id,
            production_id=production_id,
            version=1,
            kind="short",
            content={},
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(short_script)
        key = "audio/short-0.wav"
        await _tone(tmp_path / "storage" / key, 2.0, frequency=700)
        short_audio = Asset(
            id=uuid.uuid4(),
            project_id=project_id,
            kind="audio",
            storage_key=key,
            mime="audio/wav",
            size_bytes=1,
            sha256="s" * 64,
            duration_s=2.0,
            retention="until_published",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(short_audio)
        await session.flush()
        # a narração do Short entra primeiro: é a que uma busca sem roteiro devolveria
        for script_id, scene_audio in (
            (
                short_script.id,
                [{"scene_id": str(uuid.uuid4()), "asset_id": str(short_audio.id), "duration_s": 2}],
            ),
            (long_fields["script_id"], long_fields["scene_audio"]),
        ):
            session.add(
                Voiceover(
                    project_id=project_id,
                    production_id=production_id,
                    script_id=script_id,
                    provider="fake",
                    scene_audio=scene_audio,
                    word_timings=[],
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            await session.flush()
        await session.commit()

    result = await audio_job.build_audio_master(
        _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
    )

    assert result["scenes"] == 3
    async with factory() as session:
        master = await session.scalar(select(AudioMaster))
    assert master is not None
    assert round(master.duration_s * 30) == 90
