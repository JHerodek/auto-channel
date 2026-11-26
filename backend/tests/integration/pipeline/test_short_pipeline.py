"""Short ponta a ponta (F3-T01): do roteiro curto sem clipes até a timeline 9:16.

Nada é preenchido à mão: os clipes vêm do `assets.resolve` do Short, as legendas do `voice.align`
e a cadeia de jobs (`assets.resolve` → `voice.synthesize` → `voice.align` → `audio.master` →
`timeline.build`) é executada só com o que cada job enfileira.
"""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.render import Render
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.voice_profile import VoiceProfile
from autochannel.db.models.voiceover import Voiceover
from autochannel.db.repositories import projects
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import HANDLERS, JobContext
from autochannel.pipeline import (  # noqa: F401  (registra os handlers)
    assets,
    audio_master,
    timeline,
    voice,
)
from autochannel.providers.align.fake import FakeAlignmentProvider
from autochannel.providers.registry import ProviderRegistry
from autochannel.providers.stock.fake import FakeStockProvider
from autochannel.providers.tts.fake import FakeTTSProvider

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
CHAIN = ("assets.resolve", "voice.synthesize", "voice.align", "audio.master", "timeline.build")
SHORT_TEXTS = ["Você sabia disto?", "Veja o motivo agora.", "Siga o canal."]
LONG_TEXTS = ["Cena longa um.", "Cena longa dois."]


class _Ctx(JobContext):
    async def progress(self, value: float, message: str | None = None) -> None:
        return None


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "short.db"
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
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """Roteiro longo e roteiro curto, só texto: nenhuma cena tem clipe."""
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        production = Production(
            id=uuid.uuid4(),
            project_id=project.id,
            working_title="Sono",
            status="REVIEW",
            target_duration_s=40.0,
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(production)
        await session.flush()
        scripts: dict[str, Script] = {}
        for kind in ("long", "short"):
            scripts[kind] = Script(
                project_id=project.id,
                production_id=production.id,
                version=1,
                kind=kind,
                content={},
                created_at=NOW,
                updated_at=NOW,
            )
            session.add(scripts[kind])
        await session.flush()
        for kind, texts in (("long", LONG_TEXTS), ("short", SHORT_TEXTS)):
            for position, text in enumerate(texts):
                session.add(
                    Scene(
                        id=uuid.uuid4(),
                        project_id=project.id,
                        script_id=scripts[kind].id,
                        position=position,
                        section="body",
                        narration_text=text,
                        visual_query_en=f"calm room {position}",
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
                voice_id="voz",
                language="pt-BR",
                rate=1.0,
                pitch=0.0,
                style="",
                is_default=True,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        production.current_script_id = scripts["long"].id
        await session.commit()
        return project.id, production.id, scripts["short"].id


async def _drain(
    factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID, root: Path
) -> list[str]:
    """Roda os jobs da cadeia do Short na ordem em que nasceram; devolve a ordem de execução."""
    ran: list[str] = []
    done: set[uuid.UUID] = set()
    while True:
        async with factory() as session:
            rows = (await session.execute(select(Job).order_by(Job.created_at))).scalars().all()
        pending = [job for job in rows if job.type in CHAIN and job.id not in done]
        if not pending:
            return ran
        job = pending[0]
        done.add(job.id)
        ctx = _Ctx(
            job.id,
            job.type,
            "test",
            factory,
            project_id=project_id,
            allow_fake=True,
            storage_root=root / "storage",
        )
        await HANDLERS[job.type](ctx, job.payload)
        ran.append(job.type)


async def test_short_renders_from_script_to_timeline_without_manual_assets(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_stock(
        self: ProviderRegistry, _project_id: uuid.UUID, _factory: object = None
    ) -> FakeStockProvider:
        return FakeStockProvider()

    async def fake_tts(self: ProviderRegistry, _project_id: uuid.UUID) -> FakeTTSProvider:
        return FakeTTSProvider(with_timings=False)

    async def fake_aligner(self: ProviderRegistry, _project_id: uuid.UUID) -> FakeAlignmentProvider:
        return FakeAlignmentProvider()

    monkeypatch.setattr(ProviderRegistry, "stock", fake_stock)
    monkeypatch.setattr(ProviderRegistry, "tts", fake_tts)
    monkeypatch.setattr(ProviderRegistry, "aligner", fake_aligner)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, short_id = await _setup(factory)
    # o mesmo pedido que `POST …/shorts/actions/render` enfileira
    async with factory() as session:
        await enqueue(
            session,
            "assets.resolve",
            {"production_id": str(production_id), "kind": "short"},
            now=NOW,
            project_id=project_id,
        )
        await session.commit()

    ran = await _drain(factory, project_id, tmp_path)

    assert ran == list(CHAIN)
    async with factory() as session:
        short_scenes = (
            (await session.execute(select(Scene).where(Scene.script_id == short_id)))
            .scalars()
            .all()
        )
        voiceover = await session.scalar(select(Voiceover).where(Voiceover.script_id == short_id))
        render = await session.scalar(select(Render).where(Render.variant == "short_9x16"))
    assert all(scene.resolved_asset_id is not None for scene in short_scenes)
    assert voiceover is not None
    assert voiceover.word_timings  # legendas: o Short também é alinhado
    assert render is not None
    assert render.timeline["profile"]["width"] == 720
    captions: list[dict[str, Any]] = [
        cue for scene in render.timeline["scenes"] for cue in scene["captions"]
    ]
    assert captions
