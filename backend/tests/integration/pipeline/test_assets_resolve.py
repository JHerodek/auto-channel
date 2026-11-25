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
from autochannel.db.models.production import Production
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.repositories import projects
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import assets as assets_job
from autochannel.providers.registry import ProviderRegistry
from autochannel.providers.stock.fake import FakeStockProvider
from autochannel.providers.stock.port import StockCandidate

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
QUERIES = ["sono calmo", "quarto escuro", "cidade noturna"]


class CountingStock(FakeStockProvider):
    def __init__(self) -> None:
        self.downloads = 0

    async def download(self, candidate: StockCandidate, dest: Path) -> Path:
        self.downloads += 1
        return await super().download(candidate, dest)


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "assets.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def _setup(
    factory: async_sessionmaker[AsyncSession], queries: list[str]
) -> tuple[uuid.UUID, uuid.UUID, list[uuid.UUID]]:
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
        scene_ids = []
        for position, query in enumerate(queries):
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
                    visual_query_en=query,
                    target_duration_s=2.0,
                    content_hash="x",
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
        await session.flush()
        production = await session.get(Production, production_id)
        assert production is not None
        production.current_script_id = script_id
        await session.commit()
        return project.id, production_id, scene_ids


def _patch_stock(monkeypatch: pytest.MonkeyPatch, stock: CountingStock) -> None:
    async def fake_stock(
        self: ProviderRegistry, _project_id: uuid.UUID, _factory: object = None
    ) -> CountingStock:
        return stock

    monkeypatch.setattr(ProviderRegistry, "stock", fake_stock)


def _ctx(
    factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID, root: Path
) -> JobContext:
    return JobContext(
        uuid.uuid4(),
        "assets.resolve",
        "test",
        factory,
        project_id=project_id,
        storage_root=root / "storage",
    )


async def test_three_scenes_get_three_distinct_assets_and_rerun_downloads_nothing(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _setup(factory, QUERIES)
    stock = CountingStock()
    _patch_stock(monkeypatch, stock)
    ctx = _ctx(factory, project_id, tmp_path)

    first = await assets_job.resolve_assets(
        ctx, {"production_id": str(production_id), "scene_ids": None}
    )
    assert first == {"resolved": 3, "already": 0}
    async with factory() as session:
        resolved = (await session.execute(select(Scene.resolved_asset_id))).scalars().all()
    assert len(set(resolved)) == 3
    assert None not in resolved
    downloads = stock.downloads

    second = await assets_job.resolve_assets(ctx, {"production_id": str(production_id)})
    assert second == {"resolved": 0, "already": 3}
    assert stock.downloads == downloads  # rodar de novo não baixa nada


async def test_scene_without_media_fails_alone(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    queries = ["sono calmo", "sem resultado", "cidade noturna"]
    project_id, production_id, _ = await _setup(factory, queries)
    _patch_stock(monkeypatch, CountingStock())
    ctx = _ctx(factory, project_id, tmp_path)

    with pytest.raises(PermanentError) as info:
        await assets_job.resolve_assets(ctx, {"production_id": str(production_id)})
    assert info.value.code == "assets.missing"
    assert "cena 2" in info.value.args[0]
    assert "cena 1" not in info.value.args[0]
    assert "cena 3" not in info.value.args[0]
    async with factory() as session:
        filled = await session.scalar(
            select(func.count()).select_from(Scene).where(Scene.resolved_asset_id.is_not(None))
        )
    assert filled == 2  # as outras cenas foram resolvidas mesmo assim
