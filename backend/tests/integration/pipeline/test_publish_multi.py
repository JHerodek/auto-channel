"""Despacho por plataforma (F5-T01): duas redes na mesma produção são independentes."""

import uuid
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.integration.pipeline.test_publish import NOW, _ctx, _seed
from tests.integration.pipeline.test_render_segments_job import engine  # noqa: F401

from autochannel.db.models.asset import Asset
from autochannel.db.models.publication import Publication
from autochannel.db.models.render import Render
from autochannel.db.models.seo_metadata import SeoMetadata
from autochannel.db.models.social_account import SocialAccount
from autochannel.jobs.errors import PermanentError
from autochannel.pipeline import publish
from autochannel.publishers.base import Capabilities, PublicationInput, UploadContext, UploadResult
from autochannel.publishers.fake import FakePublisher

STUB_CREDENTIAL = "test-key-0000"


class _PerPlatform:
    """Publicador de teste: uma das plataformas sempre falha, as outras dão certo."""

    def __init__(self, failing: str) -> None:
        self.failing = failing
        self.sent: list[str] = []

    def __call__(self, platform: str) -> FakePublisher:
        outer = self

        class Publisher(FakePublisher):
            async def upload(self, pub: PublicationInput, ctx: UploadContext) -> UploadResult:
                if platform == outer.failing:
                    raise PermanentError(f"{platform}.rejected", "recusado pela rede simulada")
                outer.sent.append(platform)
                return await super().upload(pub, ctx)

        return Publisher(
            platform=platform,
            capabilities=Capabilities(
                native_schedule=False,
                max_video_bytes=1,
                max_duration_s=1,
                formats=frozenset({"reel"}),
            ),
        )


async def _add_instagram(
    factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID, production_id: uuid.UUID
) -> uuid.UUID:
    async with factory() as session:
        account = SocialAccount(
            id=uuid.uuid4(),
            project_id=project_id,
            platform="instagram",
            external_account_id="IG-1",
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
            storage_key="renders/vertical.mp4",
            mime="video/mp4",
            size_bytes=1,
            sha256="1" * 64,
            duration_s=4.0,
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
                timeline_hash="1" * 64,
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
                platform="instagram",
                version=1,
                title="Sono em 30 s",
                description="Reel",
                tags=[],
                hashtags=[],
                category="22",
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
                platform="instagram",
                format="reel",
                status="queued",
                use_native_schedule=False,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.commit()
        return publication_id


@pytest.fixture
def token_for_any_account(monkeypatch: pytest.MonkeyPatch) -> None:
    async def token(session: AsyncSession, ctx: object, account: SocialAccount) -> str:
        return STUB_CREDENTIAL

    monkeypatch.setattr(publish, "_access_token", token)


async def test_failure_in_one_platform_does_not_stop_the_other(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    token_for_any_account: None,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, youtube_pub = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=True
    )
    instagram_pub = await _add_instagram(factory, project_id, production_id)
    picker = _PerPlatform(failing="instagram")
    monkeypatch.setattr(publish, "publisher_for", picker)
    monkeypatch.setattr(
        publish, "publisher_for_account", lambda account, _pick=picker: _pick(account.platform)
    )
    ctx = _ctx(factory, project_id, tmp_path)

    with pytest.raises(PermanentError):
        await publish.upload_publication(ctx, {"publication_id": str(instagram_pub)})
    result = await publish.upload_publication(ctx, {"publication_id": str(youtube_pub)})

    assert result["cached"] is False
    assert picker.sent == ["youtube"]
    async with factory() as session:
        failed = await session.get(Publication, instagram_pub)
        sent = await session.get(Publication, youtube_pub)
    assert failed is not None
    assert failed.status == "failed"
    assert sent is not None
    assert sent.status == "uploaded"


async def test_rerunning_a_finished_platform_does_not_send_again(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    token_for_any_account: None,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _youtube_pub = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=True
    )
    instagram_pub = await _add_instagram(factory, project_id, production_id)
    picker = _PerPlatform(failing="none")
    monkeypatch.setattr(publish, "publisher_for", picker)
    monkeypatch.setattr(
        publish, "publisher_for_account", lambda account, _pick=picker: _pick(account.platform)
    )
    ctx = _ctx(factory, project_id, tmp_path)
    payload = {"publication_id": str(instagram_pub)}

    await publish.upload_publication(ctx, payload)
    again = await publish.upload_publication(ctx, payload)

    assert again["cached"] is True
    assert picker.sent == ["instagram"]


async def test_validation_problems_fail_before_any_upload(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    token_for_any_account: None,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _seed(factory, tmp_path, status="PUBLISHING", audited=True)
    instagram_pub = await _add_instagram(factory, project_id, production_id)
    strict = FakePublisher(platform="instagram", problems=["aspect_not_vertical"])
    monkeypatch.setattr(publish, "publisher_for", lambda platform: strict)
    monkeypatch.setattr(
        publish,
        "publisher_for_account",
        lambda account, _pick=lambda platform: strict: _pick(account.platform),
    )
    ctx = _ctx(factory, project_id, tmp_path)

    with pytest.raises(PermanentError) as info:
        await publish.upload_publication(ctx, {"publication_id": str(instagram_pub)})

    assert info.value.code == "publish.invalid"
    assert strict.calls == []
    async with factory() as session:
        row = await session.get(Publication, instagram_pub)
    assert row is not None
    assert row.status == "failed"
    assert "aspect_not_vertical" in row.last_error
