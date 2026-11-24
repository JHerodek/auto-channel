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
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.voice_profile import VoiceProfile
from autochannel.db.models.voiceover import Voiceover
from autochannel.db.repositories import projects
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import voice as voice_job
from autochannel.providers.align.fake import FakeAlignmentProvider
from autochannel.providers.registry import ProviderRegistry
from autochannel.providers.tts.fake import FakeTTSProvider
from autochannel.providers.tts.port import TTSResult, WordTiming

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
NARRATIONS = ["Primeira cena do canal.", "Segunda cena, um pouco maior.", "Terceira e última."]


class CountingTTS(FakeTTSProvider):
    def __init__(self, *, with_timings: bool = True) -> None:
        super().__init__(with_timings=with_timings)
        self.calls: list[str] = []

    async def synthesize(
        self,
        text: str,
        *,
        voice_id: str,
        rate: float = 1.0,
        pitch: float = 0.0,
        out_dir: Path,
    ) -> TTSResult:
        self.calls.append(text)
        return await super().synthesize(
            text, voice_id=voice_id, rate=rate, pitch=pitch, out_dir=out_dir
        )


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "voice.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def _setup(factory: async_sessionmaker[AsyncSession]) -> tuple[uuid.UUID, uuid.UUID]:
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        production_id, script_id = uuid.uuid4(), uuid.uuid4()
        session.add(
            Production(
                id=production_id,
                project_id=project.id,
                working_title="Sono",
                status="SCRIPT_REVIEW",
                target_duration_s=6.0,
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
        for position, text in enumerate(NARRATIONS):
            session.add(
                Scene(
                    id=uuid.uuid4(),
                    project_id=project.id,
                    script_id=script_id,
                    position=position,
                    section="body",
                    narration_text=text,
                    visual_query_en="calm room",
                    target_duration_s=2.0,
                    content_hash="x",
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
        session.add(
            VoiceProfile(
                project_id=project.id,
                name="Teste",
                provider="fake",
                voice_id="voz-de-teste",
                language="pt-BR",
                rate=1.0,
                pitch=0.0,
                style="",
                is_default=True,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        production = await session.get(Production, production_id)
        assert production is not None
        production.current_script_id = script_id
        await session.commit()
        return project.id, production_id


def _patch_tts(monkeypatch: pytest.MonkeyPatch, tts: CountingTTS) -> None:
    async def fake_tts(self: ProviderRegistry, _project_id: uuid.UUID) -> CountingTTS:
        return tts

    monkeypatch.setattr(ProviderRegistry, "tts", fake_tts)


class _NoLeaseContext(JobContext):
    """Progresso exige job reservado (coberto nos testes da fila); aqui só a lógica importa."""

    async def progress(self, value: float, message: str | None = None) -> None:
        return None


def _ctx(
    factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID, root: Path
) -> JobContext:
    return _NoLeaseContext(
        uuid.uuid4(),
        "voice.synthesize",
        "test",
        factory,
        project_id=project_id,
        allow_fake=True,
        storage_root=root / "storage",
    )


async def test_first_run_synthesizes_each_scene_and_queues_alignment(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    tts = CountingTTS()
    _patch_tts(monkeypatch, tts)

    result = await voice_job.synthesize_voice(
        _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
    )

    assert result == {"scenes": 3, "synthesized": 3, "cached": 0}
    assert tts.calls == NARRATIONS
    async with factory() as session:
        audio_assets = await session.scalar(
            select(func.count()).select_from(Asset).where(Asset.kind == "audio")
        )
        voiceover = await session.scalar(select(Voiceover))
        align_jobs = await session.scalar(
            select(func.count()).select_from(Job).where(Job.type == "voice.align")
        )
    assert audio_assets == 3
    assert voiceover is not None
    assert len(voiceover.scene_audio) == 3
    assert align_jobs == 1


async def test_rerun_uses_cache_and_calls_tts_no_more(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    tts = CountingTTS()
    _patch_tts(monkeypatch, tts)
    ctx = _ctx(factory, project_id, tmp_path)
    await voice_job.synthesize_voice(ctx, {"production_id": str(production_id)})

    result = await voice_job.synthesize_voice(ctx, {"production_id": str(production_id)})

    assert result == {"scenes": 3, "synthesized": 0, "cached": 3}
    assert len(tts.calls) == 3


async def test_changing_one_scene_text_synthesizes_only_that_scene(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    tts = CountingTTS()
    _patch_tts(monkeypatch, tts)
    ctx = _ctx(factory, project_id, tmp_path)
    await voice_job.synthesize_voice(ctx, {"production_id": str(production_id)})

    async with factory() as session:
        scene = await session.scalar(select(Scene).where(Scene.position == 0))
        assert scene is not None
        scene.narration_text = "Primeira cena reescrita."
        await session.commit()

    result = await voice_job.synthesize_voice(ctx, {"production_id": str(production_id)})

    assert result == {"scenes": 3, "synthesized": 1, "cached": 2}
    assert tts.calls[-1] == "Primeira cena reescrita."
    assert len(tts.calls) == 4


async def test_missing_default_profile_is_permanent_error(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from autochannel.jobs.errors import PermanentError

    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    async with factory() as session:
        profile = await session.scalar(select(VoiceProfile))
        assert profile is not None
        await session.delete(profile)
        await session.commit()
    _patch_tts(monkeypatch, CountingTTS())

    with pytest.raises(PermanentError) as info:
        await voice_job.synthesize_voice(
            _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
        )
    assert info.value.code == "voice.no_profile"


class CountingAligner(FakeAlignmentProvider):
    def __init__(self) -> None:
        self.calls = 0

    async def align(self, audio_path: Path, text: str, *, language: str) -> list[WordTiming]:
        self.calls += 1
        return await super().align(audio_path, text, language=language)


def _patch_aligner(monkeypatch: pytest.MonkeyPatch, aligner: CountingAligner) -> None:
    async def fake_aligner(self: ProviderRegistry, _project_id: uuid.UUID) -> CountingAligner:
        return aligner

    monkeypatch.setattr(ProviderRegistry, "aligner", fake_aligner)


async def test_native_timings_skip_the_aligner(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    _patch_tts(monkeypatch, CountingTTS(with_timings=True))
    ctx = _ctx(factory, project_id, tmp_path)
    await voice_job.synthesize_voice(ctx, {"production_id": str(production_id)})
    aligner = CountingAligner()
    _patch_aligner(monkeypatch, aligner)

    result = await voice_job.align_voice(ctx, {"production_id": str(production_id)})

    assert aligner.calls == 0
    assert result["aligned_by_model"] == 0
    async with factory() as session:
        voiceover = await session.scalar(select(Voiceover))
    assert voiceover is not None
    assert len(voiceover.word_timings) == sum(len(t.split()) for t in NARRATIONS)
    first = voiceover.word_timings[0]
    assert first["w"] == "Primeira"
    assert first["start"] == 0.0  # tempo local à cena, não absoluto
    assert {entry["scene"] for entry in voiceover.word_timings} == {
        entry["scene_id"] for entry in voiceover.scene_audio
    }


async def test_missing_native_timings_call_the_aligner_per_scene(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    _patch_tts(monkeypatch, CountingTTS(with_timings=False))
    ctx = _ctx(factory, project_id, tmp_path)
    await voice_job.synthesize_voice(ctx, {"production_id": str(production_id)})
    aligner = CountingAligner()
    _patch_aligner(monkeypatch, aligner)

    result = await voice_job.align_voice(ctx, {"production_id": str(production_id)})

    assert aligner.calls == 3
    assert result["aligned_by_model"] == 3
    async with factory() as session:
        voiceover = await session.scalar(select(Voiceover))
    assert voiceover is not None
    assert len(voiceover.word_timings) == sum(len(t.split()) for t in NARRATIONS)


async def test_regenerating_unchanged_voice_keeps_the_aligned_word_timings(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """O `voice.align` é idempotente por hash: sem mudança ele não roda de novo, então a
    síntese não pode apagar os tempos já calculados."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    _patch_tts(monkeypatch, CountingTTS())
    _patch_aligner(monkeypatch, CountingAligner())
    ctx = _ctx(factory, project_id, tmp_path)
    payload = {"production_id": str(production_id)}
    await voice_job.synthesize_voice(ctx, payload)
    await voice_job.align_voice(ctx, payload)

    await voice_job.synthesize_voice(ctx, payload)

    async with factory() as session:
        voiceover = await session.scalar(select(Voiceover))
    assert voiceover is not None
    assert len(voiceover.word_timings) == sum(len(t.split()) for t in NARRATIONS)


async def test_short_narration_uses_the_short_script_and_goes_to_the_9x16_master(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Short (F3-T01): narra o roteiro curto, sem alinhamento do longo, e vai ao mestre 9:16."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    short_script_id = uuid.uuid4()
    async with factory() as session:
        session.add(
            Script(
                id=short_script_id,
                project_id=project_id,
                production_id=production_id,
                version=1,
                kind="short",
                content={},
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        session.add(
            Scene(
                id=uuid.uuid4(),
                project_id=project_id,
                script_id=short_script_id,
                position=0,
                section="hook",
                narration_text="Um gancho curto para o Short.",
                visual_query_en="calm room",
                target_duration_s=2.0,
                content_hash="s",
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.commit()
    tts = CountingTTS()
    _patch_tts(monkeypatch, tts)

    await voice_job.synthesize_voice(
        _ctx(factory, project_id, tmp_path),
        {"production_id": str(production_id), "kind": "short"},
    )

    async with factory() as session:
        voiceover = await session.scalar(
            select(Voiceover).where(Voiceover.script_id == short_script_id)
        )
        align_jobs = await session.scalar(
            select(func.count()).select_from(Job).where(Job.type == "voice.align")
        )
        master_jobs = (await session.scalars(select(Job).where(Job.type == "audio.master"))).all()
    assert voiceover is not None
    assert tts.calls == ["Um gancho curto para o Short."]
    assert align_jobs == 0
    assert [job.payload for job in master_jobs] == [
        {"production_id": str(production_id), "variant": "short_9x16"}
    ]
