"""Playlist da série depois do upload (F3-T08): banco real, YouTube falso, sem rede."""

import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base, utcnow
from autochannel.db.engine import create_engine
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.publication import Publication
from autochannel.db.models.series import Series
from autochannel.db.models.social_account import SocialAccount
from autochannel.domain.project import ProjectStatus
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


async def test_auto_playlist_series_queues_one_playlist_job(engine: AsyncEngine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    ids = await _seed(factory, auto_playlist=True)

    await publish._enqueue_playlist(
        _ctx(factory, ids["project"]), ids["project"], ids["production"], ids["pub"], "vid-1"
    )

    async with factory() as session:
        jobs = (await session.scalars(select(Job).where(Job.type == publish.PLAYLIST_JOB))).all()
    assert len(jobs) == 1


async def test_series_without_auto_playlist_or_without_series_queues_nothing(
    engine: AsyncEngine,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    manual = await _seed(factory, auto_playlist=False)
    no_series = await _seed(factory, auto_playlist=True, with_series=False)
    ctx = _ctx(factory, manual["project"])

    await publish._enqueue_playlist(
        ctx, manual["project"], manual["production"], manual["pub"], "vid-1"
    )
    await publish._enqueue_playlist(
        ctx, no_series["project"], no_series["production"], no_series["pub"], "vid-1"
    )

    async with factory() as session:
        jobs = (await session.scalars(select(Job).where(Job.type == publish.PLAYLIST_JOB))).all()
    assert jobs == []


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
