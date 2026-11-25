"""O envio não segura o lock de escrita do SQLite durante a rede (F5-T22)."""

import time
from pathlib import Path

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.integration.pipeline.test_publish import _ctx, _seed
from tests.integration.pipeline.test_render_segments_job import engine  # noqa: F401

from autochannel.db.models.publication import Publication
from autochannel.db.models.social_account import SocialAccount
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import publish
from autochannel.publishers.fake import FakePublisher


async def test_another_writer_is_not_blocked_while_the_file_is_probed(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, _, publication_id = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=True
    )
    fake = FakePublisher()
    monkeypatch.setattr(publish, "publisher_for", lambda platform: fake)

    async def token(session: AsyncSession, ctx: JobContext, account: SocialAccount) -> str:
        return "test-token-0000"

    monkeypatch.setattr(publish, "_access_token", token)
    waited: list[float] = []

    async def slow_probe(path: Path, platform: str) -> None:
        # O ffprobe de um arquivo grande demora; outro escritor (outro job, a API) grava nesse meio.
        started = time.monotonic()
        async with factory() as other:
            await other.execute(
                update(Publication).where(Publication.id == publication_id).values(last_error="x")
            )
            await other.commit()
        waited.append(time.monotonic() - started)

    monkeypatch.setattr(publish, "_video_info", slow_probe)

    await publish.upload_publication(
        _ctx(factory, project_id, tmp_path), {"publication_id": str(publication_id)}
    )

    # Com a trava presa, o `busy_timeout` (5 s) estouraria com "database is locked".
    assert waited
    assert waited[0] < 2.0


async def test_publication_cancelled_while_the_file_is_probed_is_not_sent(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, _, publication_id = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=True
    )
    fake = FakePublisher()
    monkeypatch.setattr(publish, "publisher_for", lambda platform: fake)

    async def token(session: AsyncSession, ctx: JobContext, account: SocialAccount) -> str:
        return "test-token-0000"

    monkeypatch.setattr(publish, "_access_token", token)

    async def cancelling_probe(path: Path, platform: str) -> None:
        async with factory() as other:  # o usuário cancela no meio da leitura do arquivo
            await other.execute(
                update(Publication).where(Publication.id == publication_id).values(status="failed")
            )
            await other.commit()

    monkeypatch.setattr(publish, "_video_info", cancelling_probe)

    result = await publish.upload_publication(
        _ctx(factory, project_id, tmp_path), {"publication_id": str(publication_id)}
    )

    assert "skipped" in result
    assert fake.calls == []  # nada foi enviado
