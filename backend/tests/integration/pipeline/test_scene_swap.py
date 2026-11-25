import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.production import Production
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.repositories import projects
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import scene_swap
from autochannel.providers.registry import ProviderRegistry
from autochannel.providers.stock.fake import FakeStockProvider

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
QUERY = "sono calmo"


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "swap.db"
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
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        production_id, script_id, scene_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        session.add(
            Production(
                id=production_id,
                project_id=project.id,
                working_title="Sono",
                status="PRODUCING",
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
        session.add(
            Scene(
                id=scene_id,
                project_id=project.id,
                script_id=script_id,
                position=0,
                section="body",
                narration_text="Uma narração suficientemente longa.",
                visual_query_en=QUERY,
                target_duration_s=2.0,
                content_hash="old",
                created_at=NOW,
                updated_at=NOW,
            )
        )
        production = await session.get(Production, production_id)
        assert production is not None
        production.current_script_id = script_id
        await session.commit()
        return project.id, production_id, scene_id


class _FakeStock(FakeStockProvider):
    """Fake que lembra o que foi baixado, sem rede."""

    def __init__(self) -> None:
        self.downloads: list[str] = []

    async def download(self, candidate, dest: Path) -> Path:  # type: ignore[no-untyped-def]
        self.downloads.append(candidate.external_id)
        return await super().download(candidate, dest)


def _patch_stock(monkeypatch: pytest.MonkeyPatch, stock: _FakeStock) -> None:
    async def fake_stock(
        self: ProviderRegistry, _project_id: uuid.UUID, _factory: object = None
    ) -> _FakeStock:
        return stock

    monkeypatch.setattr(ProviderRegistry, "stock", fake_stock)


def _patch_mezzanine(monkeypatch: pytest.MonkeyPatch) -> None:
    async def copy_as_mezzanine(raw: Path, dest: Path, **_: object) -> None:
        data = await asyncio.to_thread(raw.read_bytes)
        await asyncio.to_thread(dest.write_bytes, data)

    monkeypatch.setattr(scene_swap, "build_mezzanine", copy_as_mezzanine)


def _ctx(
    factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID, root: Path
) -> JobContext:
    return JobContext(
        uuid.uuid4(),
        "assets.pick",
        "test",
        factory,
        project_id=project_id,
        allow_fake=True,
        storage_root=root / "storage",
    )


async def test_search_returns_candidates_in_the_job_result(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, scene_id = await _setup(factory)
    _patch_stock(monkeypatch, _FakeStock())

    result = await scene_swap.search_clips(
        _ctx(factory, project_id, tmp_path),
        {"production_id": str(production_id), "scene_id": str(scene_id), "query": QUERY},
    )

    assert result["query"] == QUERY
    assert len(result["candidates"]) > 0
    assert {"external_id", "author", "page_url"} <= set(result["candidates"][0])


async def test_pick_rebinds_the_scene_and_clears_its_poster(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, scene_id = await _setup(factory)
    stock = _FakeStock()
    _patch_stock(monkeypatch, stock)
    _patch_mezzanine(monkeypatch)
    search = await scene_swap.search_clips(
        _ctx(factory, project_id, tmp_path),
        {"production_id": str(production_id), "scene_id": str(scene_id), "query": QUERY},
    )
    chosen = search["candidates"][0]["external_id"]

    result = await scene_swap.pick_clip(
        _ctx(factory, project_id, tmp_path),
        {
            "production_id": str(production_id),
            "scene_id": str(scene_id),
            "query": QUERY,
            "external_id": chosen,
        },
    )

    assert result["external_id"] == chosen
    assert stock.downloads == [chosen]
    async with factory() as session:
        scene = await session.get(Scene, scene_id)
    assert scene is not None
    assert scene.resolved_asset_id is not None
    assert scene.poster_asset_id is None
    assert scene.content_hash != "old"


async def test_pick_unknown_candidate_is_permanent_error(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from autochannel.jobs.errors import PermanentError

    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, scene_id = await _setup(factory)
    _patch_stock(monkeypatch, _FakeStock())

    with pytest.raises(PermanentError) as info:
        await scene_swap.pick_clip(
            _ctx(factory, project_id, tmp_path),
            {
                "production_id": str(production_id),
                "scene_id": str(scene_id),
                "query": QUERY,
                "external_id": "nao-existe",
            },
        )
    assert info.value.code == "pick.not_found"
