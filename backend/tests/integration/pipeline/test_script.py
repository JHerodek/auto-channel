import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.scene import Scene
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


def _scene(section: str) -> dict[str, Any]:
    return {
        "section": section,
        "narration_text": NARRATION,
        "caption_text": "legenda",
        "visual_query_en": "calm night bedroom",
        "target_duration_s": 30.0,
    }


def _script(first_section: str = "hook") -> dict[str, Any]:
    body = [_scene("body") for _ in range(14)]
    return {
        "hook": "Você acorda cansado?",
        "summary": "Resumo do vídeo.",
        "cta": "Inscreva-se.",
        "disclaimer": "Não substitui um profissional de saúde.",
        "scenes": [_scene(first_section), *body, _scene("cta")],
    }


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "script.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def _setup(factory: async_sessionmaker[AsyncSession]) -> tuple[uuid.UUID, uuid.UUID]:
    async with factory() as session:
        await seed_prompts(session)
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        production = Production(
            project_id=project.id,
            working_title="Sono",
            status="IDEA_APPROVED",
            created_at=NOW_UTC,
            updated_at=NOW_UTC,
        )
        session.add(production)
        await session.commit()
        return project.id, production.id


def _patch_llm(monkeypatch: pytest.MonkeyPatch, fake: FakeLLMProvider) -> None:
    async def fake_llm(self: ProviderRegistry, _project_id: uuid.UUID) -> FakeLLMProvider:
        return fake

    monkeypatch.setattr(ProviderRegistry, "llm", fake_llm)


async def test_invalid_first_answer_is_corrected_and_review_starts(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    fake = FakeLLMProvider([_script(first_section="body"), _script()])
    _patch_llm(monkeypatch, fake)
    ctx = JobContext(uuid.uuid4(), "script.generate", "test", factory, project_id=project_id)

    result = await script_job.generate_script(ctx, {"production_id": str(production_id)})

    assert result is not None
    assert result["version"] == 1
    assert len(fake.calls) == 2  # a correção reenvia com os erros
    async with factory() as session:
        production = await session.get(Production, production_id)
        assert production is not None
        assert production.status == "SCRIPT_REVIEW"
        assert production.current_script_id is not None
        scripts = (await session.execute(select(Script))).scalars().all()
        scenes = (await session.execute(select(func.count()).select_from(Scene))).scalar_one()
        guardrails = await session.scalar(
            select(func.count()).select_from(Job).where(Job.type == "script.guardrails")
        )
    assert len(scripts) == 1
    assert scenes == 16
    assert guardrails == 1


async def test_regenerate_creates_version_two_and_keeps_version_one(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    _patch_llm(monkeypatch, FakeLLMProvider([_script()]))
    ctx = JobContext(uuid.uuid4(), "script.generate", "test", factory, project_id=project_id)
    await script_job.generate_script(ctx, {"production_id": str(production_id)})

    async with factory() as session:
        await production_service.apply_event(
            session,
            project_id=project_id,
            production_id=production_id,
            event="regenerate_script",
            now=NOW_UTC,
        )
        await session.commit()

    _patch_llm(monkeypatch, FakeLLMProvider([_script()]))
    result = await script_job.generate_script(
        ctx, {"production_id": str(production_id), "feedback": "mais curto"}
    )

    assert result is not None
    assert result["version"] == 2
    async with factory() as session:
        versions = sorted((await session.execute(select(Script.version))).scalars().all())
        first_scenes = (
            await session.execute(
                select(func.count()).select_from(Scene).join(Script).where(Script.version == 1)
            )
        ).scalar_one()
    assert versions == [1, 2]
    assert first_scenes == 16  # a versão 1 continua com as suas cenas


async def test_first_generation_failure_leaves_production_in_scripting(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`start_script` vem no início: a falha definitiva aceita o evento `fail` depois."""
    from autochannel.jobs.errors import PermanentError

    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    _patch_llm(monkeypatch, FakeLLMProvider([_script(first_section="body")] * 2))
    ctx = JobContext(uuid.uuid4(), "script.generate", "test", factory, project_id=project_id)

    with pytest.raises(PermanentError):
        await script_job.generate_script(ctx, {"production_id": str(production_id)})

    async with factory() as session:
        production = await session.get(Production, production_id)
        assert production is not None
        assert production.status == "SCRIPTING"
        failed = await production_service.fail_for_job(
            session,
            project_id=project_id,
            job_type="script.generate",
            payload={"production_id": str(production_id)},
            now=NOW_UTC,
        )
        await session.commit()
    assert failed is not None
    assert failed.status == "FAILED"
    assert failed.failed_step == "script.generate"
