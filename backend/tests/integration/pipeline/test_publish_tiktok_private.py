"""TikTok sem auditoria (F5-T04 passo 5): a publicação termina privada, com aviso, nunca pública."""

import uuid
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.integration.pipeline.test_publish import NOW, _ctx, _seed
from tests.integration.pipeline.test_render_segments_job import engine  # noqa: F401

from autochannel.db.models.asset import Asset
from autochannel.db.models.publication import Publication
from autochannel.db.models.render import Render
from autochannel.db.models.seo_metadata import SeoMetadata
from autochannel.db.models.social_account import SocialAccount
from autochannel.pipeline import publish
from autochannel.publishers.base import PublicationInput, UploadContext, UploadResult
from autochannel.publishers.fake import FakePublisher


class _SelfOnlyTikTok(FakePublisher):
    async def upload(self, pub: PublicationInput, ctx: UploadContext) -> UploadResult:
        self.calls.append(pub)
        return UploadResult(external_id="pub-1", url="", quota_units_used=0, privacy="SELF_ONLY")


async def _seed_tiktok(
    factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID, production_id: uuid.UUID
) -> uuid.UUID:
    async with factory() as session:
        account = SocialAccount(
            id=uuid.uuid4(),
            project_id=project_id,
            platform="tiktok",
            external_account_id="tt-1",
            status="connected",
            connected_at=NOW,
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(account)
        video = Asset(
            id=uuid.uuid4(),
            project_id=project_id,
            kind="render",
            storage_key="renders/short.mp4",
            mime="video/mp4",
            size_bytes=1,
            sha256="2" * 64,
            duration_s=30.0,
            retention="until_published",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(video)
        await session.flush()
        session.add(
            Render(
                id=uuid.uuid4(),
                project_id=project_id,
                production_id=production_id,
                variant="short_9x16",
                version=1,
                timeline={},
                timeline_hash="2" * 64,
                status="done",
                output_asset_id=video.id,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.add(
            SeoMetadata(
                id=uuid.uuid4(),
                project_id=project_id,
                production_id=production_id,
                platform="tiktok",
                version=1,
                title="Sono",
                description="Dormir melhor.",
                tags=[],
                hashtags=["#sono"],
                category="",
                language="pt-BR",
                made_for_kids=False,
                synthetic_content=True,
                affiliate_block=False,
                extra={},
                created_at=NOW,
                updated_at=NOW,
            )
        )
        publication_id = uuid.uuid4()
        session.add(
            Publication(
                id=publication_id,
                project_id=project_id,
                production_id=production_id,
                social_account_id=account.id,
                platform="tiktok",
                format="short",
                status="queued",
                use_native_schedule=False,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.commit()
        return publication_id


@pytest.fixture
def token(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_token(session: AsyncSession, ctx: object, account: SocialAccount) -> str:
        return "test-token-0000"

    monkeypatch.setattr(publish, "_access_token", fake_token)


async def test_self_only_result_is_private_with_a_warning_not_published(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    token: None,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _seed(factory, tmp_path, status="PUBLISHING", audited=True)
    publication_id = await _seed_tiktok(factory, project_id, production_id)
    fake = _SelfOnlyTikTok(platform="tiktok")
    monkeypatch.setattr(publish, "publisher_for", lambda platform: fake)
    ctx = _ctx(factory, project_id, tmp_path)

    await publish.upload_publication(ctx, {"publication_id": str(publication_id)})

    async with factory() as session:
        row = (
            await session.execute(select(Publication).where(Publication.id == publication_id))
        ).scalar_one()
    assert row.status == "private_unaudited"
    assert row.status != "uploaded"
    assert "SELF_ONLY" in row.last_error
    assert "TikTok" in row.last_error
    assert row.external_id == "pub-1"


async def test_caption_sent_to_tiktok_carries_the_ai_notice_when_content_is_synthetic(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    token: None,
) -> None:
    from autochannel.pipeline.seo import ai_notice

    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _seed(factory, tmp_path, status="PUBLISHING", audited=True)
    publication_id = await _seed_tiktok(factory, project_id, production_id)  # SEO sintético
    fake = _SelfOnlyTikTok(platform="tiktok")
    monkeypatch.setattr(publish, "publisher_for", lambda platform: fake)
    ctx = _ctx(factory, project_id, tmp_path)

    await publish.upload_publication(ctx, {"publication_id": str(publication_id)})

    assert fake.calls[0].caption.endswith(ai_notice("pt-BR"))
    assert fake.calls[0].synthetic_content is True
