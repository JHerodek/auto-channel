"""Acompanhamento do processamento remoto (F5-T15): link, falha, reenfileiramento e prazo."""

import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.integration.pipeline.test_publish import NOW, _ctx, _seed
from tests.integration.pipeline.test_publish_tiktok_private import _seed_tiktok
from tests.integration.pipeline.test_render_segments_job import engine  # noqa: F401

from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.publication import Publication
from autochannel.db.models.social_account import SocialAccount
from autochannel.pipeline import publish, publish_poll
from autochannel.publishers.base import (
    Capabilities,
    PublicationInput,
    RemoteStatus,
    UploadContext,
    UploadResult,
)
from autochannel.publishers.fake import FakePublisher

POLLING = Capabilities(
    native_schedule=False,
    max_video_bytes=10**9,
    max_duration_s=600,
    formats=frozenset({"short"}),
    polls_status=True,
)


class _Scripted(FakePublisher):
    """Responde ao `status()` com o estado combinado e registra as consultas."""

    def __init__(self, state: str, detail: str = "", url: str = "") -> None:
        super().__init__(platform="tiktok", capabilities=POLLING)
        self.remote = RemoteStatus(state=state, detail=detail, url=url)
        self.asked: list[str] = []

    async def upload(self, pub: PublicationInput, ctx: UploadContext) -> UploadResult:
        self.calls.append(pub)
        return UploadResult(external_id="pub-1", url="", quota_units_used=0, privacy="SELF_ONLY")

    async def status(self, external_id: str, ctx: UploadContext) -> RemoteStatus:
        self.asked.append(external_id)
        return self.remote


@pytest.fixture(autouse=True)
def token(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_token(session: AsyncSession, ctx: object, account: SocialAccount) -> str:
        return "test-token-0000"

    monkeypatch.setattr(publish, "_access_token", fake_token)


def _use(monkeypatch: pytest.MonkeyPatch, fake: _Scripted) -> None:
    monkeypatch.setattr(publish, "publisher_for", lambda platform: fake)
    monkeypatch.setattr(publish, "publisher_for_account", lambda account: fake)


async def _published(
    factory: async_sessionmaker[AsyncSession], tmp_path: Path, fake: _Scripted
) -> tuple[uuid.UUID, uuid.UUID]:
    """Semeia uma publicação do TikTok já enviada (com `external_id`) e devolve (projeto, id)."""
    project_id, production_id, _ = await _seed(factory, tmp_path, status="PUBLISHING", audited=True)
    publication_id = await _seed_tiktok(factory, project_id, production_id)
    async with factory() as session:
        row = await session.get(Publication, publication_id)
        assert row is not None
        row.external_id = "pub-1"
        row.status = "private_unaudited"
        await session.commit()
    return project_id, publication_id


async def _poll(
    factory: async_sessionmaker[AsyncSession],
    project_id: uuid.UUID,
    tmp_path: Path,
    publication_id: uuid.UUID,
    *,
    deadline_in: timedelta = timedelta(minutes=30),
) -> dict[str, object]:
    payload = publish_poll.poll_payload(publication_id, utcnow() + deadline_in, 0)
    return await publish_poll.poll_publication(_ctx(factory, project_id, tmp_path), payload)


async def _row(factory: async_sessionmaker[AsyncSession], publication_id: uuid.UUID) -> Publication:
    async with factory() as session:
        return (
            await session.execute(select(Publication).where(Publication.id == publication_id))
        ).scalar_one()


async def _poll_jobs(factory: async_sessionmaker[AsyncSession]) -> list[Job]:
    async with factory() as session:
        return list(await session.scalars(select(Job).where(Job.type == "publish.poll")))


async def test_upload_of_a_polling_network_queues_the_follow_up_in_the_same_run(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _seed(factory, tmp_path, status="PUBLISHING", audited=True)
    publication_id = await _seed_tiktok(factory, project_id, production_id)
    _use(monkeypatch, _Scripted("processing"))

    await publish.upload_publication(
        _ctx(factory, project_id, tmp_path), {"publication_id": str(publication_id)}
    )

    jobs = await _poll_jobs(factory)
    assert len(jobs) == 1
    assert jobs[0].payload["publication_id"] == str(publication_id)
    assert jobs[0].rate_key is not None
    assert jobs[0].rate_key.startswith("tiktok-status:")  # bucket próprio, longe dos envios


async def test_done_fills_the_link_and_stops_polling(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    fake = _Scripted("done", url="https://example.invalid/tiktok/pub-1")
    project_id, publication_id = await _published(factory, tmp_path, fake)
    _use(monkeypatch, fake)

    await _poll(factory, project_id, tmp_path, publication_id)

    row = await _row(factory, publication_id)
    assert row.url == "https://example.invalid/tiktok/pub-1"
    assert row.status == "private_unaudited"  # concluir o processamento não muda a privacidade
    assert fake.asked == ["pub-1"]
    assert await _poll_jobs(factory) == []


async def test_remote_failure_marks_the_publication_failed_with_the_reason(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    fake = _Scripted("failed", detail="vídeo recusado")
    project_id, publication_id = await _published(factory, tmp_path, fake)
    _use(monkeypatch, fake)

    await _poll(factory, project_id, tmp_path, publication_id)

    row = await _row(factory, publication_id)
    assert row.status == "failed"
    assert "recusado" in row.last_error
    assert await _poll_jobs(factory) == []


async def test_processing_requeues_the_next_check_with_a_delay(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    fake = _Scripted("processing")
    project_id, publication_id = await _published(factory, tmp_path, fake)
    _use(monkeypatch, fake)

    await _poll(factory, project_id, tmp_path, publication_id)

    jobs = await _poll_jobs(factory)
    assert len(jobs) == 1
    assert jobs[0].payload["attempt"] == 1
    assert jobs[0].run_after is not None
    assert (await _row(factory, publication_id)).status == "private_unaudited"


async def test_processing_past_the_deadline_fails_instead_of_looping_forever(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    fake = _Scripted("processing")
    project_id, publication_id = await _published(factory, tmp_path, fake)
    _use(monkeypatch, fake)

    await _poll(factory, project_id, tmp_path, publication_id, deadline_in=-timedelta(seconds=1))

    row = await _row(factory, publication_id)
    assert row.status == "failed"
    assert "demorou demais" in row.last_error
    assert await _poll_jobs(factory) == []


async def test_cancelled_publication_is_not_polled(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    fake = _Scripted("failed")
    project_id, publication_id = await _published(factory, tmp_path, fake)
    async with factory() as session:
        row = await session.get(Publication, publication_id)
        assert row is not None
        row.status = "cancelled"
        await session.commit()
    _use(monkeypatch, fake)

    await _poll(factory, project_id, tmp_path, publication_id)

    assert fake.asked == []
    assert NOW  # semente compartilhada
