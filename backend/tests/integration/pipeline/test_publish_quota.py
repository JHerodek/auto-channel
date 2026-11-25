"""Cota por conta no despacho (F5-T10): a rede sem cota é adiada; a outra publica."""

import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker
from tests.integration.pipeline.test_publish import NOW, _ctx, _seed
from tests.integration.pipeline.test_publish_multi import (  # noqa: F401
    _add_instagram,
    _PerPlatform,
    token_for_any_account,
)
from tests.integration.pipeline.test_render_segments_job import engine  # noqa: F401

from autochannel.db.base import utcnow
from autochannel.db.models.publication import Publication
from autochannel.jobs.errors import DeferredError
from autochannel.pipeline import publish
from autochannel.publishers import quota


async def test_platform_without_quota_is_deferred_and_the_other_publishes(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    token_for_any_account: None,  # noqa: F811
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, youtube_pub = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=True
    )
    instagram_pub = await _add_instagram(factory, project_id, production_id)
    async with factory() as session:
        pending = await session.get(Publication, instagram_pub)
        assert pending is not None
        account_id = pending.social_account_id
        # A mesma conta do Instagram já enviou uma publicação na última hora: a cota (1) está cheia.
        session.add(
            Publication(
                id=uuid.uuid4(),
                project_id=project_id,
                production_id=production_id,
                social_account_id=account_id,
                platform="instagram",
                format="post",
                status="uploaded",
                external_id="ig-old",
                use_native_schedule=False,
                created_at=NOW,
                updated_at=utcnow() - timedelta(hours=1),
            )
        )
        await session.commit()
    rule = quota.QuotaRule(
        platform="instagram",
        daily_limit=1,
        costs={"publish": 1},
        reset_tz="UTC",
        window=quota.ROLLING_24H,
    )
    monkeypatch.setitem(quota.ACCOUNT_RULES, "instagram", rule)
    picker = _PerPlatform(failing="none")
    monkeypatch.setattr(publish, "publisher_for", picker)
    monkeypatch.setattr(
        publish, "publisher_for_account", lambda account, _pick=picker: _pick(account.platform)
    )
    ctx = _ctx(factory, project_id, tmp_path)

    with pytest.raises(DeferredError) as info:
        await publish.upload_publication(ctx, {"publication_id": str(instagram_pub)})
    result = await publish.upload_publication(ctx, {"publication_id": str(youtube_pub)})

    assert info.value.code == "quota.exhausted"
    assert info.value.run_after > utcnow()
    assert result["cached"] is False
    assert picker.sent == ["youtube"]
    async with factory() as session:
        row = (
            await session.execute(select(Publication).where(Publication.id == instagram_pub))
        ).scalar_one()
    assert row.status == "queued"
    assert "reagendado" in row.last_error
