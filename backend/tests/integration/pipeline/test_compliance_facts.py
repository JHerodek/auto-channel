"""Fatos de conformidade lidos do banco: IA efetiva, produções distintas e trilha NC."""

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
from autochannel.db.models.publication import Publication
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.social_account import SocialAccount
from autochannel.db.repositories import projects
from autochannel.pipeline import compliance as compliance_pipeline
from autochannel.settings.registry import Scope
from autochannel.settings.service import SettingsService

NOW = datetime.now(UTC)


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "facts.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


def _asset(project_id: uuid.UUID, source: dict[str, object], kind: str = "video") -> Asset:
    return Asset(
        id=uuid.uuid4(),
        project_id=project_id,
        kind=kind,
        storage_key=f"x/{uuid.uuid4().hex}",
        mime="video/mp4",
        size_bytes=1,
        sha256=uuid.uuid4().hex * 2,
        source=source,
        retention="until_published",
        created_at=NOW,
        updated_at=NOW,
    )


async def _production(session: AsyncSession, project_id: uuid.UUID) -> Production:
    production = Production(
        id=uuid.uuid4(),
        project_id=project_id,
        working_title="Sono",
        status="REVIEW",
        created_at=NOW,
        updated_at=NOW,
    )
    session.add(production)
    await session.flush()
    return production


async def test_effective_asset_decides_if_the_scene_is_ai(engine: AsyncEngine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        production = await _production(session, project.id)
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
        stock = _asset(project.id, {"provider": "pexels"})
        synthetic = _asset(project.id, {"provider": "comfyui", "synthetic": True})
        session.add_all([stock, synthetic])
        await session.flush()

        def scene(position: int, source: str, asset: Asset | None) -> Scene:
            return Scene(
                project_id=project.id,
                script_id=script.id,
                position=position,
                section="body",
                narration_text="n",
                visual_source=source,
                target_duration_s=3.0,
                resolved_asset_id=asset.id if asset else None,
                content_hash="x",
                created_at=NOW,
                updated_at=NOW,
            )

        # pediu IA mas caiu para um clipe de stock: o visual efetivo não é IA
        fell_back = scene(0, "ai_video", stock)
        # origem "stock" na linha, mas o asset em uso é sintético: é IA
        mislabeled = scene(1, "stock", synthetic)
        pending_ai = scene(2, "ai_image", None)
        session.add_all([fell_back, mislabeled, pending_ai])
        await session.commit()

        assert not await compliance_pipeline._has_ai_scene(session, [fell_back])
        assert await compliance_pipeline._has_ai_scene(session, [mislabeled])
        assert await compliance_pipeline._has_ai_scene(session, [pending_ai])


async def test_mass_production_counts_distinct_published_productions(
    engine: AsyncEngine,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        accounts = []
        for index in range(2):
            account = SocialAccount(
                id=uuid.uuid4(),
                project_id=project.id,
                platform="youtube",
                external_account_id=f"UC-{index}",
                status="connected",
                connected_at=NOW,
                created_at=NOW,
                updated_at=NOW,
            )
            session.add(account)
            accounts.append(account)
        await session.flush()
        # 2 produções em 2 contas e 2 formatos = 8 linhas, mas só 2 produções distintas
        for _ in range(2):
            production = await _production(session, project.id)
            for account in accounts:
                for fmt in ("long", "short"):
                    session.add(
                        Publication(
                            project_id=project.id,
                            production_id=production.id,
                            social_account_id=account.id,
                            format=fmt,
                            status="uploaded",
                            created_at=NOW,
                            updated_at=NOW,
                        )
                    )
        await session.commit()

        assert not await compliance_pipeline._mass_production(session, project.id)

        for _ in range(3):
            extra = await _production(session, project.id)
            session.add(
                Publication(
                    project_id=project.id,
                    production_id=extra.id,
                    social_account_id=accounts[0].id,
                    status="uploaded",
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
        # fila e falha não contam como publicadas
        queued = await _production(session, project.id)
        session.add(
            Publication(
                project_id=project.id,
                production_id=queued.id,
                social_account_id=accounts[0].id,
                status="queued",
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.commit()

        assert await compliance_pipeline._mass_production(session, project.id)


async def test_music_with_the_non_commercial_flag_is_flagged(engine: AsyncEngine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        music = _asset(
            project.id,
            {"license": "Licença própria", "non_commercial": True, "author": "Beto"},
            kind="music",
        )
        session.add(music)
        await session.flush()
        await SettingsService(session).put_layer(
            Scope.PROJECT, project.id, "video", {"music_asset_id": str(music.id)}
        )
        await session.commit()

        facts = await compliance_pipeline._music_facts(session, project.id, "", [])

    assert facts["music_non_commercial"] is True


async def test_music_asset_of_another_project_is_ignored(engine: AsyncEngine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        mine = await projects.create(session, {"name": "Canal", "slug": "canal"})
        other = await projects.create(session, {"name": "Outro", "slug": "outro"})
        foreign = _asset(other.id, {"license": "X", "non_commercial": True}, kind="music")
        session.add(foreign)
        await session.flush()
        await SettingsService(session).put_layer(
            Scope.PROJECT, mine.id, "video", {"music_asset_id": str(foreign.id)}
        )
        await session.commit()

        facts = await compliance_pipeline._music_facts(session, mine.id, "", [])

    assert facts == {}
