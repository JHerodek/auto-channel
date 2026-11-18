import uuid
from collections.abc import AsyncIterator
from datetime import date
from pathlib import Path

import pytest
from pydantic import BaseModel
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.usage_record import UsageRecord
from autochannel.db.repositories import projects
from autochannel.providers.llm.port import LLMResult
from autochannel.providers.llm.usage import record_llm_usage

TODAY = date(2026, 11, 18)


class Idea(BaseModel):
    title: str


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "llm_usage.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def test_one_call_writes_two_usage_rows(engine: AsyncEngine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    result = LLMResult(parsed=Idea(title="x"), model="gemini-test", tokens_in=120, tokens_out=45)
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        await record_llm_usage(session, project.id, "gemini", result, None, TODAY)
        await session.commit()
        project_id = project.id

    async with factory() as session:
        rows = await _rows(session, project_id)
    assert {(row.metric, int(row.quantity)) for row in rows} == {
        ("tokens_in", 120),
        ("tokens_out", 45),
    }
    assert all(row.cost_usd == 0 for row in rows)


async def _rows(session: AsyncSession, project_id: uuid.UUID) -> list[UsageRecord]:
    statement = select(UsageRecord).where(UsageRecord.project_id == project_id)
    return list((await session.execute(statement)).scalars().all())
