"""Timeout de geração de vídeo por IA (F3-T24, passo 5): estoura, cancela e pede nova tentativa."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.production import Production
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.repositories import projects
from autochannel.jobs.errors import RetryableError
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import video_gen
from autochannel.providers.registry import ProviderRegistry
from autochannel.providers.video.fake import FakeVideoGenProvider
from autochannel.settings.registry import Scope
from autochannel.settings.service import SettingsService

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "timeout.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


class _FakeClock:
    """Relógio que avança 400 s a cada leitura: uma única espera já passa do teto de 1 min."""

    def __init__(self) -> None:
        self.now = 0.0

    def monotonic(self) -> float:
        self.now += 400.0
        return self.now


async def test_slow_generation_is_cancelled_and_retried(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        production = Production(
            id=uuid.uuid4(),
            project_id=project.id,
            working_title="Sono",
            status="PRODUCING",
            target_duration_s=6.0,
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(production)
        await session.flush()
        script = Script(
            id=uuid.uuid4(),
            project_id=project.id,
            production_id=production.id,
            version=1,
            kind="long",
            content={},
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(script)
        await session.flush()
        scene = Scene(
            id=uuid.uuid4(),
            project_id=project.id,
            script_id=script.id,
            position=0,
            section="body",
            narration_text="Uma narração curta.",
            visual_source="ai_video",
            visual_query_en="calm",
            video_prompt="A calm bedroom",
            target_duration_s=3.0,
            content_hash="x",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(scene)
        await SettingsService(session).put_layer(
            Scope.PROJECT, project.id, "video_gen", {"timeout_min": 1}
        )
        await session.commit()
        project_id, production_id, scene_id = project.id, production.id, scene.id

    provider = FakeVideoGenProvider(steps=10_000)  # nunca termina dentro do teste

    async def use_fake(self: ProviderRegistry, _project: uuid.UUID, _name: object) -> object:
        return provider

    monkeypatch.setattr(ProviderRegistry, "video_gen", use_fake)
    monkeypatch.setattr(video_gen, "POLL_DELAYS", (0.0,))
    monkeypatch.setattr(video_gen, "time", _FakeClock())

    ctx = JobContext(
        uuid.uuid4(),
        "assets.generate_video",
        "test",
        factory,
        project_id=project_id,
        storage_root=tmp_path / "storage",
        allow_fake=True,
    )
    with pytest.raises(RetryableError) as error:
        await video_gen.generate_scene_video(
            ctx,
            {"production_id": str(production_id), "scene_id": str(scene_id)},
        )

    assert error.value.code == "video_gen.timeout"
    assert "cancel" in provider.calls  # o servidor recebeu o cancelamento antes de sair
