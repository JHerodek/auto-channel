import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.social_account import SocialAccount
from autochannel.db.models.strategy_report import StrategyReport
from autochannel.db.models.usage_record import UsageRecord
from autochannel.db.repositories import projects
from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.jobs.registry import JobContext
from autochannel.pipeline.strategy import keywords
from autochannel.providers.llm.fake import FakeLLMProvider
from autochannel.providers.registry import ProviderRegistry
from autochannel.settings.registry import Scope
from autochannel.settings.service import SettingsService

LLM_BATCH = {
    "keywords": [
        {"term": "como dormir melhor", "popularity": 0.8},
        {"term": "Chá para relaxar", "popularity": 0.4},
    ]
}
YOUTUBE_TITLES = {
    "items": [
        {"snippet": {"title": "Como dormir melhor em 5 passos"}},
        {"snippet": {"title": "Sono profundo na prática"}},
    ]
}


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "keywords.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


class Transport:
    """Transporte falso do YouTube: conta as chamadas e responde com `payload`."""

    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.calls = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        assert "googleapis.com/youtube/v3/search" in str(request.url)
        return httpx.Response(200, json=self.payload)


async def _setup(
    engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
    *,
    youtube_suggest: bool,
    connected_account: bool = False,
    llm_responses: list[Any] | None = None,
) -> tuple[async_sessionmaker[Any], uuid.UUID, FakeLLMProvider]:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        await SettingsService(session).put_layer(
            Scope.GLOBAL, None, "strategy", {"youtube_suggest": youtube_suggest}
        )
        if connected_account:
            session.add(
                SocialAccount(
                    id=uuid.uuid4(),
                    project_id=project.id,
                    platform="youtube",
                    external_account_id="UC-test-0000",
                    connected_at=datetime(2026, 11, 1, tzinfo=UTC),
                    status="connected",
                )
            )
        await session.commit()
        project_id = project.id
    fake = FakeLLMProvider(llm_responses if llm_responses is not None else [LLM_BATCH])

    async def fake_llm(self: ProviderRegistry, _project_id: uuid.UUID) -> FakeLLMProvider:
        return fake

    monkeypatch.setattr(ProviderRegistry, "llm", fake_llm)
    return factory, project_id, fake


def _ctx(factory: async_sessionmaker[Any], project_id: uuid.UUID) -> JobContext:
    return JobContext(uuid.uuid4(), "strategy.keywords", "test", factory, project_id=project_id)


async def _report(factory: async_sessionmaker[Any]) -> StrategyReport:
    async with factory() as session:
        row: StrategyReport | None = await session.scalar(
            select(StrategyReport).where(StrategyReport.kind == "keywords")
        )
    assert row is not None
    return row


async def test_writes_ranked_report_with_youtube_off_and_no_youtube_calls(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory, project_id, fake = await _setup(engine, monkeypatch, youtube_suggest=False)
    transport = Transport(YOUTUBE_TITLES)
    monkeypatch.setattr(
        keywords,
        "_http_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(transport.handler)),
    )

    result = await keywords.search_keywords(
        _ctx(factory, project_id), {"project_id": str(project_id), "seed": "sono"}
    )

    assert result["count"] == 2
    assert result["youtube_calls"] == 0
    assert transport.calls == 0
    assert len(fake.calls) == 1
    report = await _report(factory)
    assert report.period
    items = report.content["items"]
    assert [item["term"] for item in items] == ["como dormir melhor", "Chá para relaxar"]
    assert items[0]["score"] == round(0.6 * 0.8 + 0.4 * 1.0, 4)
    assert report.content["sources"] == ["llm"]
    assert report.content["warnings"] == []


async def test_youtube_enabled_with_account_spends_quota_and_merges_sources(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory, project_id, _ = await _setup(
        engine, monkeypatch, youtube_suggest=True, connected_account=True
    )
    transport = Transport(YOUTUBE_TITLES)

    async def fake_token(_session: Any, _ctx: JobContext, _account: SocialAccount) -> str:
        return "token-de-teste"

    monkeypatch.setattr(keywords, "_youtube_token", fake_token)
    monkeypatch.setattr(
        keywords,
        "_http_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(transport.handler)),
    )

    result = await keywords.search_keywords(
        _ctx(factory, project_id), {"project_id": str(project_id), "seed": "sono"}
    )

    assert result["youtube_calls"] == 1
    assert transport.calls == 1
    report = await _report(factory)
    assert report.content["sources"] == ["llm", "youtube"]
    async with factory() as session:
        quota_units = await session.scalar(
            select(func.sum(UsageRecord.quantity)).where(UsageRecord.metric == "quota_units")
        )
    assert int(quota_units or 0) == 100  # search.list custa 100 unidades
    terms = {item["key"]: item for item in report.content["items"]}
    assert terms["como dormir melhor"]["sources"] == ["llm"]
    assert "youtube" in terms["como dormir melhor em 5 passos"]["sources"]


async def test_youtube_enabled_without_account_warns_and_makes_no_call(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory, project_id, _ = await _setup(engine, monkeypatch, youtube_suggest=True)
    transport = Transport(YOUTUBE_TITLES)
    monkeypatch.setattr(
        keywords,
        "_http_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(transport.handler)),
    )

    await keywords.search_keywords(
        _ctx(factory, project_id), {"project_id": str(project_id), "seed": "sono"}
    )

    assert transport.calls == 0
    report = await _report(factory)
    assert report.content["warnings"] == ["youtube.not_connected"]


async def test_invalid_seed_is_permanent_error(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory, project_id, fake = await _setup(engine, monkeypatch, youtube_suggest=False)

    with pytest.raises(PermanentError) as info:
        await keywords.search_keywords(
            _ctx(factory, project_id), {"project_id": str(project_id), "seed": " x "}
        )

    assert info.value.code == "strategy.invalid_seed"
    assert fake.calls == []


async def test_retry_after_youtube_failure_reserves_the_quota_once(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory, project_id, _ = await _setup(
        engine,
        monkeypatch,
        youtube_suggest=True,
        connected_account=True,
        llm_responses=[LLM_BATCH, LLM_BATCH],
    )
    transport = Transport(YOUTUBE_TITLES)
    state = {"calls": 0}

    def flaky(request: httpx.Request) -> httpx.Response:
        state["calls"] += 1
        if state["calls"] == 1:
            return httpx.Response(503, json={})
        return transport.handler(request)

    async def fake_token(_session: Any, _ctx: JobContext, _account: SocialAccount) -> str:
        return "token-de-teste"

    monkeypatch.setattr(keywords, "_youtube_token", fake_token)
    monkeypatch.setattr(
        keywords, "_http_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(flaky))
    )
    ctx = _ctx(factory, project_id)  # mesmo job nas duas tentativas
    payload = {"project_id": str(project_id), "seed": "sono"}

    with pytest.raises(RetryableError):
        await keywords.search_keywords(ctx, payload)
    await keywords.search_keywords(ctx, payload)

    async with factory() as session:
        quota_units = await session.scalar(
            select(func.sum(UsageRecord.quantity)).where(UsageRecord.metric == "quota_units")
        )
    assert int(quota_units or 0) == 100  # reservada uma vez, não 200


async def test_account_needing_reconnect_is_not_used_for_youtube(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy import update

    factory, project_id, _ = await _setup(
        engine, monkeypatch, youtube_suggest=True, connected_account=True
    )
    async with factory() as session:
        await session.execute(update(SocialAccount).values(status="needs_reconnect"))
        await session.commit()

    await keywords.search_keywords(
        _ctx(factory, project_id), {"project_id": str(project_id), "seed": "sono"}
    )

    assert (await _report(factory)).content["warnings"] == ["youtube.not_connected"]
