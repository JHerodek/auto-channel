import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.production import Production
from autochannel.db.models.script import Script
from autochannel.db.models.seo_metadata import SeoMetadata
from autochannel.db.repositories import projects
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import seo
from autochannel.providers.llm.fake import FakeLLMProvider
from autochannel.providers.llm.prompts.loader import seed_prompts
from autochannel.providers.registry import ProviderRegistry

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
DISCLAIMER = "Não substitui um profissional de saúde."


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "seo.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


def _seo(title: str) -> dict[str, Any]:
    return {
        "title": title,
        "description_intro": "Uma introdução informativa sobre rotina de sono.",
        "tags": ["sono", "rotina"],
        "hashtags": ["#sono"],
        "category_hint": "Saúde",
    }


async def _setup(factory: async_sessionmaker[AsyncSession]) -> tuple[uuid.UUID, uuid.UUID]:
    async with factory() as session:
        await seed_prompts(session)
        project = await projects.create(
            session, {"name": "Canal", "slug": "canal", "niche": "Saúde"}
        )
        production_id, script_id = uuid.uuid4(), uuid.uuid4()
        session.add(
            Production(
                id=production_id,
                project_id=project.id,
                working_title="Sono",
                status="SCRIPT_REVIEW",
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        session.add(
            Script(
                id=script_id,
                project_id=project.id,
                production_id=production_id,
                version=1,
                kind="long",
                content={"summary": "Resumo.", "disclaimer": DISCLAIMER},
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        production = await session.get(Production, production_id)
        assert production is not None
        production.current_script_id = script_id
        await session.commit()
        return project.id, production_id


async def test_long_title_is_corrected_on_the_second_attempt(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    fake = FakeLLMProvider([_seo("a" * 101), _seo("Como dormir melhor")])

    async def fake_llm(self: ProviderRegistry, _project_id: uuid.UUID) -> FakeLLMProvider:
        return fake

    monkeypatch.setattr(ProviderRegistry, "llm", fake_llm)
    ctx = JobContext(uuid.uuid4(), "seo.generate", "test", factory, project_id=project_id)
    sections = [[0, "Introdução"], [45.2, "Rotina"], [150.0, "Erros"]]
    result = await seo.generate_seo(
        ctx, {"production_id": str(production_id), "sections": sections, "total_s": 300}
    )

    assert result is not None
    assert len(fake.calls) == 2
    async with factory() as session:
        row = (await session.execute(select(SeoMetadata))).scalar_one()
    assert row.title == "Como dormir melhor"
    assert row.version == 1
    assert "0:00 Introdução" in row.description
    assert "0:45 Rotina" in row.description
    assert "2:30 Erros" in row.description
    assert DISCLAIMER in row.description
    assert row.made_for_kids is False


async def test_without_sections_the_description_has_no_chapters(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    fake = FakeLLMProvider([_seo("Como dormir melhor")])

    async def fake_llm(self: ProviderRegistry, _project_id: uuid.UUID) -> FakeLLMProvider:
        return fake

    monkeypatch.setattr(ProviderRegistry, "llm", fake_llm)
    ctx = JobContext(uuid.uuid4(), "seo.generate", "test", factory, project_id=project_id)
    await seo.generate_seo(ctx, {"production_id": str(production_id)})
    async with factory() as session:
        row = (await session.execute(select(SeoMetadata))).scalar_one()
    assert "0:00" not in row.description
    assert DISCLAIMER in row.description
