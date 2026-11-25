"""A produção só fecha quando toda a matriz de distribuição terminou (F5-T19)."""

import uuid
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.integration.pipeline.test_publish import NOW, _seed
from tests.integration.pipeline.test_render_segments_job import engine  # noqa: F401

from autochannel.db.models.production import Production
from autochannel.db.models.publication import Publication
from autochannel.db.models.social_account import SocialAccount
from autochannel.pipeline import distribution_state


async def _add_publication(
    factory: async_sessionmaker[AsyncSession],
    project_id: uuid.UUID,
    production_id: uuid.UUID,
    *,
    platform: str,
    status: str,
) -> uuid.UUID:
    async with factory() as session:
        account = SocialAccount(
            id=uuid.uuid4(),
            project_id=project_id,
            platform=platform,
            external_account_id=f"{platform}-1",
            status="connected",
            connected_at=NOW,
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(account)
        await session.flush()  # a FK da publicação exige a conta já gravada
        publication_id = uuid.uuid4()
        session.add(
            Publication(
                id=publication_id,
                project_id=project_id,
                production_id=production_id,
                social_account_id=account.id,
                platform=platform,
                format="short",
                status=status,
                use_native_schedule=False,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.commit()
        return publication_id


async def _set_status(
    factory: async_sessionmaker[AsyncSession], publication_id: uuid.UUID, status: str
) -> None:
    async with factory() as session:
        row = await session.get(Publication, publication_id)
        assert row is not None
        row.status = status
        await session.commit()


async def _close(
    factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID, production_id: uuid.UUID
) -> str:
    async with factory() as session:
        await distribution_state.close_if_done(
            session, project_id=project_id, production_id=production_id, now=NOW
        )
        await session.commit()
    async with factory() as session:
        production = await session.get(Production, production_id)
        assert production is not None
        return production.status


async def test_first_network_finishing_does_not_publish_the_production(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, youtube = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=True
    )
    tiktok = await _add_publication(
        factory, project_id, production_id, platform="tiktok", status="queued"
    )
    await _set_status(factory, tiktok, "private_unaudited")  # o curto termina primeiro

    # O vídeo longo do YouTube ainda está na fila: a produção não fecha.
    assert await _close(factory, project_id, production_id) == "PUBLISHING"

    await _set_status(factory, youtube, "uploaded")
    assert await _close(factory, project_id, production_id) == "PUBLISHED"


async def test_all_publications_failing_leaves_the_production_publishing(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, youtube = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=True
    )
    await _set_status(factory, youtube, "failed")

    assert await _close(factory, project_id, production_id) == "PUBLISHING"  # retry reabre


async def test_a_failed_network_does_not_block_the_others_from_closing(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, youtube = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=True
    )
    tiktok = await _add_publication(
        factory, project_id, production_id, platform="tiktok", status="failed"
    )
    await _set_status(factory, youtube, "uploaded")

    assert tiktok
    assert await _close(factory, project_id, production_id) == "PUBLISHED"


async def test_production_outside_publishing_is_left_alone(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, youtube = await _seed(
        factory, tmp_path, status="REVIEW", audited=True
    )
    await _set_status(factory, youtube, "uploaded")

    assert await _close(factory, project_id, production_id) == "REVIEW"
