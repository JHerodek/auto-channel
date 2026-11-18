import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.idea import Idea
from autochannel.db.models.production import Production
from autochannel.db.models.usage_record import UsageRecord
from autochannel.db.repositories import projects
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import ideation
from autochannel.providers.llm.fake import FakeLLMProvider
from autochannel.providers.llm.prompts.loader import seed_prompts
from autochannel.providers.registry import ProviderRegistry


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "ideation.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


def _batch(*titles: str) -> dict[str, Any]:
    return {
        "ideas": [
            {
                "title": title,
                "angle": "ângulo",
                "rationale": "motivo",
                "keywords": ["sono"],
                "score": 0.7,
            }
            for title in titles
        ]
    }


async def test_generates_only_non_repeated_ideas(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        await seed_prompts(session)
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        session.add(Production(project_id=project.id, working_title="Sono profundo", status="IDEA"))
        await session.commit()
        project_id = project.id

    fake = FakeLLMProvider(
        [_batch("5 hábitos para dormir melhor", "Sono profundo!", "Chá para relaxar à noite")]
    )

    async def fake_llm(self: ProviderRegistry, _project_id: uuid.UUID) -> FakeLLMProvider:
        return fake

    monkeypatch.setattr(ProviderRegistry, "llm", fake_llm)
    job_id = uuid.uuid4()
    ctx = JobContext(job_id, "ideation.generate", "test", factory, project_id=project_id)

    result = await ideation.generate_ideas(ctx, {"project_id": str(project_id), "count": 3})

    assert result == {"inserted": 2, "discarded": 1}
    assert len(fake.calls) == 1
    async with factory() as session:
        titles = set((await session.execute(select(Idea.title))).scalars().all())
        usage = await session.scalar(select(func.count()).select_from(UsageRecord))
    assert titles == {"5 hábitos para dormir melhor", "Chá para relaxar à noite"}
    assert usage == 2


async def test_rate_limit_becomes_retryable(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    from autochannel.jobs.errors import RetryableError
    from autochannel.providers.llm.errors import RateLimitedError

    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        await seed_prompts(session)
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        await session.commit()
        project_id = project.id

    fake = FakeLLMProvider([RateLimitedError(30.0)])

    async def fake_llm(self: ProviderRegistry, _project_id: uuid.UUID) -> FakeLLMProvider:
        return fake

    monkeypatch.setattr(ProviderRegistry, "llm", fake_llm)
    ctx = JobContext(uuid.uuid4(), "ideation.generate", "test", factory, project_id=project_id)
    with pytest.raises(RetryableError) as info:
        await ideation.generate_ideas(ctx, {"project_id": str(project_id)})
    assert info.value.code == "provider.rate_limited"


async def test_count_out_of_range_is_permanent(engine: AsyncEngine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    ctx = JobContext(uuid.uuid4(), "ideation.generate", "test", factory)
    with pytest.raises(PermanentError):
        await ideation.generate_ideas(ctx, {"project_id": str(uuid.uuid4()), "count": 99})
