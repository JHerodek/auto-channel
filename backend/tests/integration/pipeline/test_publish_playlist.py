"""Playlist da série depois do upload (F3-T08): banco real, YouTube falso, sem rede."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base, utcnow
from autochannel.db.engine import create_engine
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.publication import Publication
from autochannel.db.models.series import Series
from autochannel.db.models.social_account import SocialAccount
from autochannel.db.models.usage_record import UsageRecord
from autochannel.domain.project import ProjectStatus
from autochannel.jobs.errors import RetryableError
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import publish


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "playlist.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def _seed(
    factory: async_sessionmaker[AsyncSession], *, auto_playlist: bool, with_series: bool = True
) -> dict[str, uuid.UUID]:
    now = utcnow()
    ids = {name: uuid.uuid4() for name in ("project", "production", "account", "pub", "series")}
    async with factory() as session:
        session.add(
            Project(
                id=ids["project"],
                name="Canal",
                slug=f"canal-{uuid.uuid4().hex[:6]}",
                language="pt-BR",
                timezone="America/Sao_Paulo",
                status=ProjectStatus.ACTIVE,
                created_at=now,
                updated_at=now,
            )
        )
        await session.flush()
        session.add(
            Series(
                id=ids["series"],
                project_id=ids["project"],
                name="Sono em 3 passos",
                description="",
                playlist_refs={},
                position=0,
                auto_playlist=auto_playlist,
                created_at=now,
                updated_at=now,
            )
        )
        await session.flush()
        session.add(
            Production(
                id=ids["production"],
                project_id=ids["project"],
                series_id=ids["series"] if with_series else None,
                working_title="Sono",
                status="PUBLISHED",
                target_duration_s=300.0,
                created_at=now,
                updated_at=now,
            )
        )
        session.add(
            SocialAccount(
                id=ids["account"],
                project_id=ids["project"],
                platform="youtube",
                external_account_id="UC-canal",
                status="connected",
                connected_at=now,
                created_at=now,
                updated_at=now,
            )
        )
        await session.flush()
        session.add(
            Publication(
                id=ids["pub"],
                project_id=ids["project"],
                production_id=ids["production"],
                social_account_id=ids["account"],
                format="long",
                status="uploaded",
                external_id="vid-1",
                use_native_schedule=True,
                created_at=now,
                updated_at=now,
            )
        )
        await session.commit()
    return ids


def _ctx(factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID) -> JobContext:
    return JobContext(uuid.uuid4(), publish.PLAYLIST_JOB, "test", factory, project_id=project_id)


def _patch_http(monkeypatch: pytest.MonkeyPatch, handler: Any) -> None:
    monkeypatch.setattr(
        publish,
        "_playlist_http_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )

    async def token(session: AsyncSession, ctx: JobContext, account: Any) -> str:
        return "tok-falso"

    monkeypatch.setattr(publish, "_access_token", token)


async def _enqueue(
    factory: async_sessionmaker[AsyncSession], pub_id: uuid.UUID, *, commit: bool = True
) -> None:
    async with factory() as session:
        publication = await session.get(Publication, pub_id)
        assert publication is not None
        await publish._enqueue_playlist(session, publication)
        if commit:
            await session.commit()


async def _playlist_jobs(factory: async_sessionmaker[AsyncSession]) -> list[Job]:
    async with factory() as session:
        return list(
            (await session.scalars(select(Job).where(Job.type == publish.PLAYLIST_JOB))).all()
        )


async def test_auto_playlist_series_queues_one_playlist_job(engine: AsyncEngine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    ids = await _seed(factory, auto_playlist=True)

    await _enqueue(factory, ids["pub"])
    await _enqueue(factory, ids["pub"])  # retentativa: a chave de idempotência segura

    assert len(await _playlist_jobs(factory)) == 1


async def test_enqueue_shares_the_callers_transaction(engine: AsyncEngine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    ids = await _seed(factory, auto_playlist=True)

    async with factory() as session:
        publication = await session.get(Publication, ids["pub"])
        assert publication is not None
        await publish._enqueue_playlist(session, publication)
        await session.rollback()  # o processo cai antes do commit: nada do job fica para trás

    assert await _playlist_jobs(factory) == []


async def test_series_without_auto_playlist_or_without_series_queues_nothing(
    engine: AsyncEngine,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    manual = await _seed(factory, auto_playlist=False)
    no_series = await _seed(factory, auto_playlist=True, with_series=False)

    await _enqueue(factory, manual["pub"])
    await _enqueue(factory, no_series["pub"])

    assert await _playlist_jobs(factory) == []


async def test_short_and_other_networks_never_enter_the_series_playlist(
    engine: AsyncEngine,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    short = await _seed(factory, auto_playlist=True)
    tiktok = await _seed(factory, auto_playlist=True)
    async with factory() as session:
        (await session.get(Publication, short["pub"])).format = "short"  # type: ignore[union-attr]
        (await session.get(Publication, tiktok["pub"])).platform = "tiktok"  # type: ignore[union-attr]
        await session.commit()

    await _enqueue(factory, short["pub"])
    await _enqueue(factory, tiktok["pub"])

    assert await _playlist_jobs(factory) == []


async def test_cached_upload_retry_still_queues_the_playlist(
    engine: AsyncEngine,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    ids = await _seed(factory, auto_playlist=True)
    ctx = JobContext(
        uuid.uuid4(),
        "publish.upload",
        "test",
        factory,
        project_id=ids["project"],
        storage_root=Path("."),
    )

    result = await publish.upload_publication(ctx, {"publication_id": str(ids["pub"])})

    assert result["cached"] is True
    assert len(await _playlist_jobs(factory)) == 1


async def test_two_videos_of_a_new_series_create_a_single_playlist(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    ids = await _seed(factory, auto_playlist=True)
    second = uuid.uuid4()
    async with factory() as session:
        base = await session.get(Publication, ids["pub"])
        assert base is not None
        second_production = uuid.uuid4()
        session.add(
            Production(
                id=second_production,
                project_id=ids["project"],
                series_id=ids["series"],
                working_title="Sono 2",
                status="PUBLISHED",
                target_duration_s=300.0,
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        await session.flush()
        session.add(
            Publication(
                id=second,
                project_id=ids["project"],
                production_id=second_production,
                social_account_id=ids["account"],
                format="long",
                status="uploaded",
                external_id="vid-2",
                use_native_schedule=True,
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        await session.commit()
    created: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/playlists"):
            created.append("playlist")
            return httpx.Response(200, json={"id": "PL-1"})
        return httpx.Response(200, json={"id": "item"})

    _patch_http(monkeypatch, handler)

    def job(video: str, pub: uuid.UUID) -> Any:
        return publish.publish_playlist(
            _ctx(factory, ids["project"]),
            {"series_id": str(ids["series"]), "publication_id": str(pub), "video_id": video},
        )

    await asyncio.gather(job("vid-1", ids["pub"]), job("vid-2", second))

    assert created == ["playlist"]


async def test_retry_does_not_reserve_the_playlist_quota_again(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    ids = await _seed(factory, auto_playlist=True)
    attempts = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/playlists"):
            attempts["n"] += 1
            if attempts["n"] == 1:
                return httpx.Response(503)
            return httpx.Response(200, json={"id": "PL-1"})
        return httpx.Response(200, json={"id": "item"})

    _patch_http(monkeypatch, handler)
    payload = {
        "series_id": str(ids["series"]),
        "publication_id": str(ids["pub"]),
        "video_id": "vid-1",
    }
    with pytest.raises(RetryableError):
        await publish.publish_playlist(_ctx(factory, ids["project"]), payload)
    await publish.publish_playlist(_ctx(factory, ids["project"]), payload)

    async with factory() as session:
        used = await session.scalar(
            select(func.sum(UsageRecord.quantity)).where(UsageRecord.provider == "youtube")
        )
    assert used == 100  # playlists.insert (50) + playlistItems.insert (50), uma vez cada


async def test_job_creates_the_playlist_once_adds_the_video_and_is_idempotent(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    ids = await _seed(factory, auto_playlist=True)
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(f"{request.method} {request.url.path}")
        if request.url.path.endswith("/playlists"):
            return httpx.Response(200, json={"id": "PL-1"})
        return httpx.Response(200, json={"id": "item-1"})

    _patch_http(monkeypatch, handler)
    payload = {
        "series_id": str(ids["series"]),
        "publication_id": str(ids["pub"]),
        "video_id": "vid-1",
    }
    ctx = _ctx(factory, ids["project"])

    first = await publish.publish_playlist(ctx, payload)
    second = await publish.publish_playlist(ctx, payload)

    assert first == {"playlist_id": "PL-1", "item_id": "item-1", "created": True}
    assert second["cached"] is True
    assert calls == [
        "POST /youtube/v3/playlists",
        "POST /youtube/v3/playlistItems",
    ]
    async with factory() as session:
        series = await session.get(Series, ids["series"])
    assert series is not None
    assert series.playlist_refs["youtube"] == "PL-1"
    assert series.playlist_refs["youtube_items"] == {"vid-1": "item-1"}


async def test_existing_playlist_is_reused_without_creating_another(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    ids = await _seed(factory, auto_playlist=True)
    async with factory() as session:
        series = await session.get(Series, ids["series"])
        assert series is not None
        series.playlist_refs = {"youtube": "PL-antiga"}
        await session.commit()
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return httpx.Response(200, json={"id": "item-2"})

    _patch_http(monkeypatch, handler)

    await publish.publish_playlist(
        _ctx(factory, ids["project"]),
        {"series_id": str(ids["series"]), "publication_id": str(ids["pub"]), "video_id": "vid-1"},
    )

    assert paths == ["/youtube/v3/playlistItems"]
