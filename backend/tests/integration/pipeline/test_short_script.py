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
from autochannel.db.models.script import Script
from autochannel.db.repositories import projects
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import productions as production_service
from autochannel.pipeline import script as script_job
from autochannel.providers.llm.fake import FakeLLMProvider
from autochannel.providers.llm.prompts.loader import seed_prompts
from autochannel.providers.registry import ProviderRegistry

NOW_UTC = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
NARRATION = "Uma narração clara e curta que explica o assunto do vídeo."


def _scene(section: str, seconds: float) -> dict[str, Any]:
    return {
        "section": section,
        "narration_text": NARRATION,
        "caption_text": "legenda",
        "visual_query_en": "calm night bedroom",
        "target_duration_s": seconds,
    }


def _long() -> dict[str, Any]:
    body = [_scene("body", 30.0) for _ in range(14)]
    return {
        "hook": "Você acorda cansado?",
        "summary": "Resumo do vídeo.",
        "cta": "Inscreva-se.",
        "disclaimer": "Não substitui um profissional de saúde.",
        "scenes": [_scene("hook", 30.0), *body, _scene("cta", 30.0)],
    }


def _short() -> dict[str, Any]:
    return {
        "hook": "Você acorda cansado?",
        "summary": "Trecho do vídeo.",
        "cta": "Veja o vídeo completo.",
        "disclaimer": "Não substitui um profissional de saúde.",
        "scenes": [
            _scene("hook", 3.0),
            _scene("body", 9.0),
            _scene("body", 9.0),
            _scene("body", 9.0),
            _scene("cta", 10.0),
        ],
    }


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "short.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


def _patch_llm(monkeypatch: pytest.MonkeyPatch, fake: FakeLLMProvider) -> None:
    async def fake_llm(self: ProviderRegistry, _project_id: uuid.UUID) -> FakeLLMProvider:
        return fake

    monkeypatch.setattr(ProviderRegistry, "llm", fake_llm)


async def _setup_with_long(
    factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> tuple[uuid.UUID, uuid.UUID, JobContext]:
    async with factory() as session:
        await seed_prompts(session)
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        from autochannel.db.models.production import Production

        production = Production(
            project_id=project.id,
            working_title="Sono",
            status="IDEA_APPROVED",
            created_at=NOW_UTC,
            updated_at=NOW_UTC,
        )
        session.add(production)
        await session.commit()
        project_id, production_id = project.id, production.id
    _patch_llm(monkeypatch, FakeLLMProvider([_long()]))
    ctx = JobContext(uuid.uuid4(), "script.generate", "test", factory, project_id=project_id)
    await script_job.generate_script(ctx, {"production_id": str(production_id)})
    return project_id, production_id, ctx


async def test_short_is_a_child_of_the_current_long_script(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, ctx = await _setup_with_long(factory, monkeypatch)
    _patch_llm(monkeypatch, FakeLLMProvider([_short()]))

    result = await script_job.generate_script(
        ctx, {"production_id": str(production_id), "kind": "short"}
    )

    assert result is not None
    assert result["kind"] == "short"
    assert result["version"] == 1
    async with factory() as session:
        long_script = (
            await session.execute(select(Script).where(Script.kind == "long"))
        ).scalar_one()
        short = (await session.execute(select(Script).where(Script.kind == "short"))).scalar_one()
    assert short.parent_script_id == long_script.id
    assert short.project_id == project_id


async def test_regenerating_long_marks_short_stale_without_deleting_it(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, ctx = await _setup_with_long(factory, monkeypatch)
    _patch_llm(monkeypatch, FakeLLMProvider([_short()]))
    await script_job.generate_script(ctx, {"production_id": str(production_id), "kind": "short"})

    async with factory() as session:
        await production_service.apply_event(
            session,
            project_id=project_id,
            production_id=production_id,
            event="regenerate_script",
            now=NOW_UTC,
        )
        await session.commit()
    _patch_llm(monkeypatch, FakeLLMProvider([_long()]))
    await script_job.generate_script(ctx, {"production_id": str(production_id)})

    async with factory() as session:
        short = (await session.execute(select(Script).where(Script.kind == "short"))).scalar_one()
    assert short.content["stale"] is True
    assert short.version == 1


async def test_short_without_long_script_is_refused(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    from autochannel.db.models.production import Production
    from autochannel.jobs.errors import PermanentError

    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        await seed_prompts(session)
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        production = Production(
            project_id=project.id,
            working_title="Sono",
            status="SCRIPT_REVIEW",
            created_at=NOW_UTC,
            updated_at=NOW_UTC,
        )
        session.add(production)
        await session.commit()
        project_id, production_id = project.id, production.id
    _patch_llm(monkeypatch, FakeLLMProvider([_short()]))
    ctx = JobContext(uuid.uuid4(), "script.generate", "test", factory, project_id=project_id)

    with pytest.raises(PermanentError) as error:
        await script_job.generate_script(
            ctx, {"production_id": str(production_id), "kind": "short"}
        )
    assert error.value.code == "script.long_missing"
