import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.asset import Asset
from autochannel.db.models.production import Production
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.thumbnail import Thumbnail
from autochannel.db.repositories import projects
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import thumbnails as thumbs_job
from autochannel.providers.llm.fake import FakeLLMProvider
from autochannel.providers.llm.prompts.loader import seed_prompts
from autochannel.providers.registry import ProviderRegistry

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "thumbs.db"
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
        await seed_prompts(session)
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        base = Asset(
            project_id=project.id,
            kind="video",
            storage_key="projects/x/video/ab/base.mp4",
            mime="video/mp4",
            size_bytes=1,
            sha256="a" * 64,
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(base)
        await session.flush()
        production_id, script_id = uuid.uuid4(), uuid.uuid4()
        session.add(
            Production(
                id=production_id,
                project_id=project.id,
                working_title="Sono",
                status="SCRIPT_REVIEW",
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
        session.add(
            Scene(
                project_id=project.id,
                script_id=script_id,
                position=0,
                section="hook",
                narration_text="Uma narração suficientemente longa aqui.",
                visual_query_en="calm room",
                target_duration_s=5.0,
                resolved_asset_id=base.id,
                content_hash="x",
                created_at=NOW,
                updated_at=NOW,
            )
        )
        production = await session.get(Production, production_id)
        assert production is not None
        production.current_script_id = script_id
        await session.commit()
        return project.id, production_id


async def _fake_frame(video: Path, out_png: Path, *, at_s: float = 0.5) -> Path:
    Image.linear_gradient("L").convert("RGB").resize((640, 360)).save(out_png)
    return out_png


async def test_three_variants_with_the_first_selected(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    fake = FakeLLMProvider([{"variants": ["Dorme mal?", "Sono profundo", "7 dicas"]}])

    async def fake_llm(self: ProviderRegistry, _project_id: uuid.UUID) -> FakeLLMProvider:
        return fake

    monkeypatch.setattr(ProviderRegistry, "llm", fake_llm)
    monkeypatch.setattr(thumbs_job, "extract_frame", _fake_frame)
    ctx = JobContext(
        uuid.uuid4(),
        "thumbnail.generate",
        "test",
        factory,
        project_id=project_id,
        storage_root=tmp_path / "storage",
    )

    result: dict[str, Any] | None = await thumbs_job.generate_thumbnails(
        ctx, {"production_id": str(production_id)}
    )

    assert result == {"variants": 3}
    async with factory() as session:
        rows = (
            (await session.execute(select(Thumbnail).order_by(Thumbnail.variant_index)))
            .scalars()
            .all()
        )
        thumb_assets = await session.scalar(
            select(func.count()).select_from(Asset).where(Asset.kind == "thumbnail")
        )
    assert [r.variant_index for r in rows] == [0, 1, 2]
    assert [r.is_selected for r in rows] == [True, False, False]
    assert thumb_assets == 3
    assert all(r.asset_id is not None for r in rows)


async def test_too_many_words_is_retried(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    fake = FakeLLMProvider(
        [
            {"variants": ["uma frase bem longa demais aqui", "ok", "dez"]},
            {"variants": ["Dorme mal?", "Sono profundo", "7 dicas"]},
        ]
    )

    async def fake_llm(self: ProviderRegistry, _project_id: uuid.UUID) -> FakeLLMProvider:
        return fake

    monkeypatch.setattr(ProviderRegistry, "llm", fake_llm)
    monkeypatch.setattr(thumbs_job, "extract_frame", _fake_frame)
    ctx = JobContext(
        uuid.uuid4(),
        "thumbnail.generate",
        "test",
        factory,
        project_id=project_id,
        storage_root=tmp_path / "storage",
    )
    await thumbs_job.generate_thumbnails(ctx, {"production_id": str(production_id)})
    assert len(fake.calls) == 2


async def test_image_hook_is_used_directly_and_the_work_folder_is_removed(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    storage_root = tmp_path / "storage"
    async with factory() as session:
        asset = await session.scalar(select(Asset).where(Asset.kind == "video"))
        assert asset is not None
        asset.kind = "image"
        asset.storage_key = "projects/x/image/ab/base.png"
        await session.commit()
    image = storage_root / "projects/x/image/ab/base.png"
    image.parent.mkdir(parents=True)
    Image.new("RGB", (640, 360), (20, 80, 160)).save(image)
    fake = FakeLLMProvider([{"variants": ["Dorme mal?", "Sono profundo", "7 dicas"]}])

    async def fake_llm(self: ProviderRegistry, _project_id: uuid.UUID) -> FakeLLMProvider:
        return fake

    async def no_extract(*_args: object, **_kwargs: object) -> Path:
        raise AssertionError("imagem não passa pelo ffmpeg")

    monkeypatch.setattr(ProviderRegistry, "llm", fake_llm)
    monkeypatch.setattr(thumbs_job, "extract_frame", no_extract)
    ctx = JobContext(
        uuid.uuid4(),
        "thumbnail.generate",
        "test",
        factory,
        project_id=project_id,
        storage_root=storage_root,
    )

    result = await thumbs_job.generate_thumbnails(ctx, {"production_id": str(production_id)})

    assert result == {"variants": 3}
    assert not list(storage_root.glob("thumbs-*"))
