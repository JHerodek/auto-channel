"""Limpeza real (F1-T28): arquivo e linha somem; narração e prévia ficam intactas."""

import hashlib
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from autochannel.db.base import Base, utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.production import Production
from autochannel.db.models.render import Render
from autochannel.db.models.voiceover import Voiceover
from autochannel.db.repositories import projects
from autochannel.jobs.errors import DeferredError
from autochannel.jobs.registry import JobContext
from autochannel.storage import usage
from autochannel.storage.cleanup import apply_plan, cleanup_storage, load_facts
from autochannel.storage.local import LocalStorage
from autochannel.storage.retention import plan_cleanup

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)


@pytest.fixture
async def factory(tmp_path: Path) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    db_engine: AsyncEngine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'store.db'}")
    async with db_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield async_sessionmaker(db_engine, expire_on_commit=False)
    finally:
        await db_engine.dispose()


def _asset(
    project_id: uuid.UUID,
    key: str,
    kind: str,
    role: str,
    root: Path,
    age: timedelta = timedelta(days=2),
) -> Asset:
    path = root / "storage" / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * 100)
    return Asset(
        id=uuid.uuid4(),
        project_id=project_id,
        kind=kind,
        storage_key=key,
        mime="application/octet-stream",
        size_bytes=100,
        sha256=hashlib.sha256(key.encode()).hexdigest(),
        source={"role": role} if role else {},
        retention="until_published",
        created_at=NOW - age,
        updated_at=NOW - age,
    )


async def test_published_production_loses_segments_and_render_but_keeps_narration(
    factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        production_id = uuid.uuid4()
        session.add(
            Production(
                id=production_id,
                project_id=project.id,
                working_title="Sono",
                status="PUBLISHED",
                target_duration_s=480,
                created_at=NOW - timedelta(days=30),
                updated_at=NOW - timedelta(days=8),
            )
        )
        segment = _asset(project.id, "seg/a.mp4", "segment", "", tmp_path)
        render = _asset(project.id, "renders/out.mp4", "render", "", tmp_path)
        voice = _asset(project.id, "voice/a.mp3", "audio", "voice", tmp_path)
        session.add_all([segment, render, voice])
        await session.flush()
        session.add(
            Render(
                id=uuid.uuid4(),
                project_id=project.id,
                production_id=production_id,
                variant="long_16x9",
                version=1,
                timeline={},
                timeline_hash="0" * 64,
                status="done",
                output_asset_id=render.id,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.add(
            Voiceover(
                id=uuid.uuid4(),
                project_id=project.id,
                production_id=production_id,
                script_id=uuid.uuid4(),
                provider="fake",
                audio_asset_id=voice.id,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.commit()
        ids = {"segment": segment.id, "render": render.id, "voice": voice.id}
        keys = {"segment": segment.storage_key, "render": render.storage_key}

    storage_root = tmp_path / "storage"
    ctx = JobContext(uuid.uuid4(), "storage.cleanup", "test", factory, storage_root=storage_root)
    result = await cleanup_storage(ctx, {})

    assert result["deleted"] == 2
    assert not (storage_root / keys["segment"]).exists()
    assert not (storage_root / keys["render"]).exists()
    async with factory() as session:
        remaining = set((await session.execute(select(Asset.id))).scalars().all())
    assert ids["segment"] not in remaining
    assert ids["render"] not in remaining
    assert ids["voice"] in remaining


async def test_dry_run_reports_without_deleting(
    factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        segment = _asset(project.id, "seg/b.mp4", "segment", "", tmp_path)
        session.add(segment)
        await session.commit()

    async with factory() as session:
        assets, productions = await load_facts(session)
        actions = plan_cleanup(assets, productions, NOW)
        preview = await apply_plan(
            session, LocalStorage(tmp_path / "storage"), actions, dry_run=True
        )

    assert preview.deleted == 1
    assert preview.bytes_freed == 100
    assert (tmp_path / "storage" / "seg" / "b.mp4").exists()
    async with factory() as session:
        assert (await session.execute(select(Asset))).scalars().first() is not None


async def test_full_disk_defers_new_work(
    factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def tiny_quota(_session: AsyncSession) -> int:
        return 1000

    monkeypatch.setattr(usage, "quota_bytes", tiny_quota)
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        session.add(
            Asset(
                id=uuid.uuid4(),
                project_id=project.id,
                kind="render",
                storage_key="renders/big.mp4",
                mime="video/mp4",
                size_bytes=1000,
                sha256="0" * 64,
                retention="until_published",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        await session.commit()

    async with factory() as session:
        with pytest.raises(DeferredError) as error:
            await usage.ensure_space(session, NOW)

    assert error.value.code == "storage.full"
    assert error.value.run_after > NOW


async def test_stale_production_keeps_narration_that_has_no_role_in_source(
    factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    """A narração real é gravada sem `source.role`; o vínculo com `voiceovers` a protege."""
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        production_id = uuid.uuid4()
        session.add(
            Production(
                id=production_id,
                project_id=project.id,
                working_title="Parado",
                status="REVIEW",
                target_duration_s=480,
                created_at=utcnow() - timedelta(days=40),
                updated_at=utcnow() - timedelta(days=30),
            )
        )
        voice = _asset(project.id, "voice/real.mp3", "audio", "", tmp_path)
        stock = _asset(project.id, "stock/clip.mp4", "video", "", tmp_path)
        session.add_all([voice, stock])
        await session.flush()
        session.add(
            Voiceover(
                id=uuid.uuid4(),
                project_id=project.id,
                production_id=production_id,
                script_id=uuid.uuid4(),
                provider="fake",
                audio_asset_id=voice.id,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.commit()
        voice_id = voice.id

    async with factory() as session:
        assets, productions = await load_facts(session)
        actions = plan_cleanup(assets, productions, utcnow())

    assert voice_id not in {action.asset_id for action in actions}


async def test_orphan_intermediate_respects_24h_grace_after_ingest(
    factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    """Regressão: arquivo recém-ingerido ainda sem vínculo NÃO pode ser apagado."""
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        fresh = _asset(project.id, "seg/fresh.mp4", "segment", "", tmp_path, timedelta(minutes=5))
        old = _asset(project.id, "seg/old.mp4", "segment", "", tmp_path, timedelta(hours=25))
        session.add_all([fresh, old])
        await session.commit()
        fresh_id, old_id = fresh.id, old.id

    async with factory() as session:
        assets, productions = await load_facts(session)
        actions = plan_cleanup(assets, productions, NOW)
        result = await apply_plan(
            session, LocalStorage(tmp_path / "storage"), actions, dry_run=False
        )
        await session.commit()

    assert result.deleted == 1
    assert (tmp_path / "storage" / "seg/fresh.mp4").exists()
    assert not (tmp_path / "storage" / "seg/old.mp4").exists()
    async with factory() as session:
        assert await session.get(Asset, fresh_id) is not None
        assert await session.get(Asset, old_id) is None
