"""Publicação com banco real e publicador falso (F1-T24a): sem rede, sem duplicar."""

import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.integration.pipeline.test_render_segments_job import engine  # noqa: F401

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.publication import Publication
from autochannel.db.models.render import Render
from autochannel.db.models.seo_metadata import SeoMetadata
from autochannel.db.models.social_account import SocialAccount
from autochannel.jobs.errors import DeferredError, PermanentError
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import publish
from autochannel.publishers import quota
from autochannel.publishers.base import (
    Capabilities,
    PublicationInput,
    UploadContext,
    UploadResult,
)
from autochannel.publishers.errors import AuthRejectedError
from autochannel.publishers.fake import FakePublisher
from autochannel.publishers.youtube.tokens import mark_revoked

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
STUB_CREDENTIAL = "test-key-0000"  # valor inventado, só para os testes


@pytest.fixture
def fake_publisher(monkeypatch: pytest.MonkeyPatch) -> FakePublisher:
    fake = FakePublisher()
    monkeypatch.setattr(publish, "publisher_for", lambda platform: fake)

    async def token(session: AsyncSession, ctx: JobContext, account: SocialAccount) -> str:
        return STUB_CREDENTIAL

    monkeypatch.setattr(publish, "_access_token", token)
    return fake


async def _seed(
    factory: async_sessionmaker[AsyncSession],
    root: Path,
    *,
    status: str,
    audited: bool,
    with_seo: bool = True,
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """Canal com produção, render pronto, conta do YouTube e uma publicação na fila."""
    async with factory() as session:
        project = Project(
            id=uuid.uuid4(),
            name="Canal",
            slug=f"canal-{uuid.uuid4().hex[:6]}",
            language="pt-BR",
            timezone="America/Sao_Paulo",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(project)
        await session.flush()
        production_id = uuid.uuid4()
        session.add(
            Production(
                id=production_id,
                project_id=project.id,
                working_title="Sono",
                status=status,
                target_duration_s=6.0,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        video = Asset(
            id=uuid.uuid4(),
            project_id=project.id,
            kind="render",
            storage_key="renders/out.mp4",
            mime="video/mp4",
            size_bytes=1,
            sha256="0" * 64,
            duration_s=4.7,
            retention="until_published",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(video)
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
                output_asset_id=video.id,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        if with_seo:
            session.add(
                SeoMetadata(
                    id=uuid.uuid4(),
                    project_id=project.id,
                    production_id=production_id,
                    platform="youtube",
                    version=1,
                    title="Sono: 3 hábitos",
                    description="Descrição do vídeo",
                    tags=["sono"],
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
        await session.flush()
        account_id = uuid.uuid4()
        session.add(
            SocialAccount(
                id=account_id,
                project_id=project.id,
                platform="youtube",
                external_account_id="UC-canal",
                status="connected",
                connected_at=NOW,
                extra={"api_audit_approved": audited},
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        publication_id = uuid.uuid4()
        session.add(
            Publication(
                id=publication_id,
                project_id=project.id,
                production_id=production_id,
                social_account_id=account_id,
                format="long",
                status="queued",
                scheduled_at=None,
                use_native_schedule=True,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.commit()
        return project.id, production_id, publication_id


def _ctx(
    factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID, root: Path
) -> JobContext:
    return JobContext(
        uuid.uuid4(),
        "publish.upload",
        "test",
        factory,
        project_id=project_id,
        allow_fake=True,
        storage_root=root / "storage",
    )


async def test_first_run_sends_and_a_rerun_does_not_duplicate(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    fake_publisher: FakePublisher,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, publication_id = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=True
    )
    ctx = _ctx(factory, project_id, tmp_path)
    payload = {"publication_id": str(publication_id)}

    first = await publish.upload_publication(ctx, payload)
    second = await publish.upload_publication(ctx, payload)

    assert len(fake_publisher.calls) == 1
    assert first["cached"] is False
    assert second["cached"] is True
    async with factory() as session:
        row = await session.get(Publication, publication_id)
        production = await session.get(Production, production_id)
    assert row is not None
    assert production is not None
    assert row.external_id == first["external_id"]
    assert row.status == "uploaded"
    assert production.status == "PUBLISHED"


async def test_unaudited_account_uploads_private_with_a_warning(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    fake_publisher: FakePublisher,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, _, publication_id = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=False
    )
    ctx = _ctx(factory, project_id, tmp_path)

    await publish.upload_publication(ctx, {"publication_id": str(publication_id)})

    sent: PublicationInput = fake_publisher.calls[0]
    assert sent.publish_at is None
    async with factory() as session:
        row = await session.get(Publication, publication_id)
    assert row is not None
    assert row.status == "private_unaudited"
    assert "auditoria" in row.last_error


async def test_upload_without_seo_is_refused_before_sending(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    fake_publisher: FakePublisher,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, _, publication_id = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=True, with_seo=False
    )
    ctx = _ctx(factory, project_id, tmp_path)

    with pytest.raises(PermanentError) as error:
        await publish.upload_publication(ctx, {"publication_id": str(publication_id)})

    assert error.value.code == "publish.no_seo"
    assert fake_publisher.calls == []


async def test_schedule_is_blocked_when_compliance_fails(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    fake_publisher: FakePublisher,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _seed(
        factory, tmp_path, status="SCHEDULED", audited=True, with_seo=False
    )
    ctx = _ctx(factory, project_id, tmp_path)

    with pytest.raises(PermanentError) as error:
        await publish.schedule_publication(ctx, {"production_id": str(production_id)})

    assert error.value.code == "compliance.blocking"


async def test_revoked_token_marks_the_publication_failed(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, _, publication_id = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=True
    )

    class Rejecting:
        capabilities = Capabilities(
            native_schedule=True,
            max_video_bytes=1,
            max_duration_s=1,
            formats=frozenset({"long"}),
        )
        platform = "youtube"

        async def validate(self, pub: PublicationInput) -> list[str]:
            return []

        async def upload(self, pub: PublicationInput, ctx: UploadContext) -> UploadResult:
            raise AuthRejectedError("youtube", "token recusado")

    async def token(session: AsyncSession, ctx: JobContext, account: SocialAccount) -> str:
        return STUB_CREDENTIAL

    monkeypatch.setattr(publish, "publisher_for", lambda platform: Rejecting())
    monkeypatch.setattr(publish, "_access_token", token)
    ctx = _ctx(factory, project_id, tmp_path)

    with pytest.raises(PermanentError):
        await publish.upload_publication(ctx, {"publication_id": str(publication_id)})

    async with factory() as session:
        row = await session.get(Publication, publication_id)
    assert row is not None
    assert row.status == "failed"
    assert row.external_id is None


async def test_revoked_token_persists_the_revoked_status_of_the_account(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, _, publication_id = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=True
    )

    async def revoked(
        session: AsyncSession | None, kek: object, account: SocialAccount, **kwargs: object
    ) -> str:
        # Como o provedor real: sem sessão de quem chama, grava a revogação numa sessão curta.
        await mark_revoked(session, kwargs.get("session_factory"), account.id)  # type: ignore[arg-type]
        raise PermanentError("youtube.token_revoked", "revogado")

    sent: list[object] = []

    class Sender:
        capabilities = Capabilities(
            native_schedule=True, max_video_bytes=1, max_duration_s=1, formats=frozenset({"long"})
        )

        async def validate(self, pub: PublicationInput) -> list[str]:
            return []

        async def upload(self, pub: PublicationInput, ctx: UploadContext) -> UploadResult:
            sent.append("upload")
            raise AssertionError("não deveria enviar com o token revogado")

    monkeypatch.setattr(publish, "publisher_for", lambda platform: Sender())
    monkeypatch.setattr(publish, "access_token_for", revoked)
    ctx = _ctx(factory, project_id, tmp_path)
    ctx.kek = object()  # type: ignore[assignment]

    with pytest.raises(PermanentError):
        await publish.upload_publication(ctx, {"publication_id": str(publication_id)})

    async with factory() as session:
        row = await session.get(Publication, publication_id)
        assert row is not None
        account = await session.get(SocialAccount, row.social_account_id)
    assert account is not None
    assert account.status == "revoked"  # a UI precisa pedir a reconexão
    assert sent == []


async def test_upload_after_disconnect_fails_clearly_without_sending(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    fake_publisher: FakePublisher,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, _, publication_id = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=True
    )
    async with factory() as session:
        publication = await session.get(Publication, publication_id)
        assert publication is not None
        account = await session.get(SocialAccount, publication.social_account_id)
        assert account is not None
        account.status = "disconnected"
        await session.commit()
    ctx = _ctx(factory, project_id, tmp_path)

    with pytest.raises(PermanentError) as error:
        await publish.upload_publication(ctx, {"publication_id": str(publication_id)})

    assert error.value.code == "publish.account_disconnected"
    assert "desconectada" in str(error.value)
    assert fake_publisher.calls == []
    async with factory() as session:
        row = await session.get(Publication, publication_id)
    assert row is not None
    assert row.status == "failed"
    assert row.last_error is not None
    assert "reconecte" in row.last_error


async def test_schedule_after_disconnect_asks_to_connect(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, publication_id = await _seed(
        factory, tmp_path, status="REVIEW", audited=True
    )
    async with factory() as session:
        publication = await session.get(Publication, publication_id)
        assert publication is not None
        account = await session.get(SocialAccount, publication.social_account_id)
        assert account is not None
        account.status = "disconnected"
        # Compliance answers given, so the only thing missing is the connected account.
        seo = await session.scalar(
            select(SeoMetadata).where(SeoMetadata.production_id == production_id)
        )
        assert seo is not None
        seo.extra = {"synthetic_reviewed": True, "kids_reviewed": True}
        await session.commit()
    ctx = _ctx(factory, project_id, tmp_path)

    with pytest.raises(PermanentError) as error:
        await publish.schedule_publication(ctx, {"production_id": str(production_id)})

    assert error.value.code == "publish.no_account", str(error.value)


async def test_exhausted_quota_defers_the_job_without_sending_or_spending_an_attempt(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    fake_publisher: FakePublisher,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, _, publication_id = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=True
    )
    now = utcnow()
    async with factory() as session:
        for _ in range(6):  # 6 x 1600 = 9600: o sétimo upload não cabe
            await quota.reserve(
                session,
                quota.YOUTUBE,
                "videos.insert",
                now=now,
                project_id=project_id,
                job_id=None,
            )
        await session.commit()
    ctx = _ctx(factory, project_id, tmp_path)

    with pytest.raises(DeferredError) as error:
        await publish.upload_publication(ctx, {"publication_id": str(publication_id)})

    assert error.value.code == "quota.exhausted"
    assert error.value.run_after > now
    assert fake_publisher.calls == []
    async with factory() as session:
        row = await session.get(Publication, publication_id)
    assert row is not None
    assert row.status == "queued"
    assert "reagendado" in row.last_error
