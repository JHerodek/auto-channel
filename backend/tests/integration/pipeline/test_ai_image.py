"""Cena `ai_image` (F3-T09, passo 5): gera a imagem com o fake e marca como sintética."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.asset import Asset
from autochannel.db.models.production import Production
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.repositories import projects
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import ai_image
from autochannel.providers.image.fake import FakeImageGenProvider
from autochannel.providers.registry import ProviderRegistry

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "ai_image.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def test_ai_image_scene_gets_a_synthetic_image_asset(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        production = Production(
            project_id=project.id,
            working_title="Sono",
            status="PRODUCING",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(production)
        await session.flush()
        script = Script(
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
            project_id=project.id,
            script_id=script.id,
            position=0,
            section="body",
            narration_text="Uma narração curta.",
            visual_source="ai_image",
            visual_prompt="Um quarto calmo à noite, estilo ilustrado",
            target_duration_s=5.0,
            content_hash="x",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(scene)
        await session.commit()
        project_id, production_id, scene_id = project.id, production.id, scene.id

    async def fake_image(
        self: ProviderRegistry, _project_id: uuid.UUID, before_call: object
    ) -> object:
        return FakeImageGenProvider()

    monkeypatch.setattr(ProviderRegistry, "image", fake_image)
    ctx = JobContext(
        uuid.uuid4(),
        "assets.generate_image",
        "test",
        factory,
        project_id=project_id,
        storage_root=tmp_path / "storage",
    )

    result = await ai_image.generate_scene_image(
        ctx, {"production_id": str(production_id), "scene_id": str(scene_id)}
    )

    assert result["provider"] == "fake"
    async with factory() as session:
        refreshed = await session.get(Scene, scene_id)
        assert refreshed is not None
        assert refreshed.resolved_asset_id is not None
        asset = await session.get(Asset, refreshed.resolved_asset_id)
    assert asset is not None
    assert asset.kind == "image"
    assert asset.source["synthetic"] is True


async def _seed_scene(
    factory: async_sessionmaker[AsyncSession], slug: str
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    async with factory() as session:
        project = await projects.create(session, {"name": slug, "slug": slug})
        production = Production(
            project_id=project.id,
            working_title="Sono",
            status="PRODUCING",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(production)
        await session.flush()
        script = Script(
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
            project_id=project.id,
            script_id=script.id,
            position=0,
            section="body",
            narration_text="x",
            visual_source="ai_image",
            visual_prompt="p",
            target_duration_s=5.0,
            content_hash="x",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(scene)
        await session.commit()
        return project.id, production.id, scene.id


async def test_scene_or_production_of_another_scope_is_not_found(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_a, production_a, _ = await _seed_scene(factory, "a")
    project_b, production_b, scene_b = await _seed_scene(factory, "b")

    def ctx(project_id: uuid.UUID) -> JobContext:
        return JobContext(
            uuid.uuid4(),
            "assets.generate_image",
            "test",
            factory,
            project_id=project_id,
            storage_root=tmp_path / "storage",
        )

    # cena do projeto B numa produção do projeto A
    with pytest.raises(PermanentError, match="cena ou produção"):
        await ai_image.generate_scene_image(
            ctx(project_a), {"production_id": str(production_a), "scene_id": str(scene_b)}
        )
    # produção de outro projeto que o do job
    with pytest.raises(PermanentError, match="cena ou produção"):
        await ai_image.generate_scene_image(
            ctx(project_a), {"production_id": str(production_b), "scene_id": str(scene_b)}
        )
    assert project_b != project_a
