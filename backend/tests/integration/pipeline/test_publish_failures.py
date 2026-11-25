"""Falha permanente do envio (F5-T18): a publicação acaba `failed`, nunca presa em `queued`."""

import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.integration.pipeline.test_publish import (  # noqa: F401
    _ctx,
    _seed,
    fake_publisher,
)
from tests.integration.pipeline.test_render_segments_job import engine  # noqa: F401

from autochannel.db.base import utcnow
from autochannel.db.models.publication import Publication
from autochannel.db.models.render import Render
from autochannel.db.models.seo_metadata import SeoMetadata
from autochannel.db.models.usage_record import UsageRecord
from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.pipeline import publish
from autochannel.publishers import quota
from autochannel.publishers.base import PublicationInput, UploadContext, UploadResult
from autochannel.publishers.fake import FakePublisher


async def _row(factory: async_sessionmaker[AsyncSession], publication_id: uuid.UUID) -> Publication:
    async with factory() as session:
        return (
            await session.execute(select(Publication).where(Publication.id == publication_id))
        ).scalar_one()


@pytest.mark.parametrize("missing", ["render", "seo"])
async def test_missing_inputs_fail_the_publication_with_a_reason(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    fake_publisher: FakePublisher,  # noqa: F811
    missing: str,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, _, publication_id = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=True
    )
    async with factory() as session:
        table = Render if missing == "render" else SeoMetadata
        await session.execute(delete(table))
        await session.commit()

    with pytest.raises(PermanentError):
        await publish.upload_publication(
            _ctx(factory, project_id, tmp_path), {"publication_id": str(publication_id)}
        )

    row = await _row(factory, publication_id)
    assert row.status == "failed"  # antes ficava em `queued`, sem aviso
    assert row.last_error


async def test_schedule_already_in_the_past_fails_the_publication(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    fake_publisher: FakePublisher,  # noqa: F811
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, _, publication_id = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=True
    )
    async with factory() as session:
        row = await session.get(Publication, publication_id)
        assert row is not None
        row.scheduled_at = utcnow() - timedelta(hours=1)
        row.use_native_schedule = True
        await session.commit()

    with pytest.raises(PermanentError) as info:
        await publish.upload_publication(
            _ctx(factory, project_id, tmp_path), {"publication_id": str(publication_id)}
        )

    assert info.value.code == "publish.schedule_in_past"
    assert (await _row(factory, publication_id)).status == "failed"


async def test_a_cancelled_publication_is_not_overwritten_by_the_failure(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    fake_publisher: FakePublisher,  # noqa: F811
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, _, publication_id = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=True
    )
    async with factory() as session:
        await session.execute(delete(Render))
        row = await session.get(Publication, publication_id)
        assert row is not None
        row.status = "cancelled"
        await session.commit()

    with pytest.raises(PermanentError):
        await publish.upload_publication(
            _ctx(factory, project_id, tmp_path), {"publication_id": str(publication_id)}
        )

    assert (await _row(factory, publication_id)).status == "cancelled"


class _FlakyThenFine(FakePublisher):
    """Falha de forma transitória antes de gravar qualquer estado de retomada."""

    def __init__(self, failures: int) -> None:
        super().__init__(platform="youtube")
        self.failures = failures

    async def upload(self, pub: PublicationInput, ctx: UploadContext) -> UploadResult:
        if self.failures > 0:
            self.failures -= 1
            raise RetryableError("youtube.network", "sem rede")
        return await super().upload(pub, ctx)


async def test_transient_retries_reserve_the_youtube_quota_only_once(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    from autochannel.db.models.social_account import SocialAccount
    from autochannel.jobs.registry import JobContext

    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, _, publication_id = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=True
    )
    flaky = _FlakyThenFine(failures=3)
    monkeypatch.setattr(publish, "publisher_for", lambda platform: flaky)

    async def token(session: AsyncSession, ctx: JobContext, account: SocialAccount) -> str:
        return "test-key-0000"

    monkeypatch.setattr(publish, "_access_token", token)
    ctx = _ctx(factory, project_id, tmp_path)
    payload = {"publication_id": str(publication_id)}

    for _ in range(3):
        with pytest.raises(RetryableError):
            await publish.upload_publication(ctx, payload)
    await publish.upload_publication(ctx, payload)  # a quarta tentativa envia

    async with factory() as session:
        reserved = list(
            await session.scalars(select(UsageRecord).where(UsageRecord.provider == "youtube"))
        )
    inserts = [row for row in reserved if int(row.quantity) == quota.YOUTUBE.costs["videos.insert"]]
    assert len(inserts) == 1  # antes: uma reserva por tentativa (4800 unidades "fantasma")
    assert (await _row(factory, publication_id)).status in {"uploaded", "private_unaudited"}
