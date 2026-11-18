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
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.repositories import projects
from autochannel.domain.errors import DomainError
from autochannel.jobs.ratelimit import LIMITS
from autochannel.pipeline import productions as service
from autochannel.providers.registry import load_ai_limits
from autochannel.settings.registry import Scope
from autochannel.settings.service import SettingsService

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "productions.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def _new_production(session: AsyncSession) -> tuple[uuid.UUID, uuid.UUID]:
    project = await projects.create(session, {"name": "Canal", "slug": "canal"})
    production = Production(project_id=project.id, working_title="Sono", status="IDEA")
    session.add(production)
    await session.flush()
    return project.id, production.id


async def _jobs(session: AsyncSession, type_: str) -> list[Job]:
    rows = await session.execute(select(Job).where(Job.type == type_))
    return list(rows.scalars().all())


async def test_approve_idea_enqueues_exactly_one_job(engine: AsyncEngine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        project_id, production_id = await _new_production(session)
        await session.commit()

    async with factory() as session:
        row = await service.apply_event(
            session,
            project_id=project_id,
            production_id=production_id,
            event="approve_idea",
            now=NOW,
        )
        assert row.status == "IDEA_APPROVED"
        await session.commit()

    async with factory() as session:
        assert len(await _jobs(session, "script.generate")) == 1


async def test_failure_after_enqueue_leaves_nothing_behind(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        project_id, production_id = await _new_production(session)
        await session.commit()

    async def boom(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("falha depois do enqueue")

    monkeypatch.setattr(service, "record", boom)
    async with factory() as session:
        with pytest.raises(RuntimeError):
            await service.apply_event(
                session,
                project_id=project_id,
                production_id=production_id,
                event="approve_idea",
                now=NOW,
            )
        await session.rollback()

    async with factory() as session:
        assert await _jobs(session, "script.generate") == []
        production = await session.get(Production, production_id)
        assert production is not None
        assert production.status == "IDEA"


async def test_second_approval_is_409_and_creates_no_second_job(engine: AsyncEngine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        project_id, production_id = await _new_production(session)
        await session.commit()

    async with factory() as session:
        await service.apply_event(
            session,
            project_id=project_id,
            production_id=production_id,
            event="approve_idea",
            now=NOW,
        )
        await session.commit()

    async with factory() as session:
        with pytest.raises(DomainError) as info:
            await service.apply_event(
                session,
                project_id=project_id,
                production_id=production_id,
                event="approve_idea",
                now=NOW,
            )
        await session.rollback()
        assert info.value.status == 409
        assert len(await _jobs(session, "script.generate")) == 1


async def test_other_project_cannot_touch_the_production(engine: AsyncEngine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        _, production_id = await _new_production(session)
        await session.commit()
    async with factory() as session:
        with pytest.raises(DomainError) as info:
            await service.apply_event(
                session,
                project_id=uuid.uuid4(),
                production_id=production_id,
                event="approve_idea",
                now=NOW,
            )
    assert info.value.status == 404


async def test_regenerate_script_enqueues_a_new_job_after_the_first_one_succeeded(
    engine: AsyncEngine,
) -> None:
    """Regression: same payload => same idempotency key reused the finished job, so the
    production stayed in SCRIPTING forever."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        project_id, production_id = await _new_production(session)
        await session.commit()

    async def apply(event: str) -> None:
        async with factory() as session:
            await service.apply_event(
                session,
                project_id=project_id,
                production_id=production_id,
                event=event,
                now=NOW,
            )
            await session.commit()

    await apply("approve_idea")
    await apply("start_script")
    await apply("script_ready")
    async with factory() as session:
        for job in await _jobs(session, "script.generate"):
            job.status = "succeeded"
        await session.commit()

    await apply("regenerate_script")

    async with factory() as session:
        queued = [j for j in await _jobs(session, "script.generate") if j.status == "queued"]
    assert len(queued) == 1


async def test_llm_jobs_from_the_state_machine_carry_the_rate_key_and_limits(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:

    monkeypatch.delitem(LIMITS, "gemini", raising=False)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        project_id, production_id = await _new_production(session)
        await SettingsService(session).put_layer(
            Scope.PROJECT, project_id, "ai", {"rpm": 7, "rpd": 3}
        )
        await session.commit()

    async with factory() as session:
        await service.apply_event(
            session,
            project_id=project_id,
            production_id=production_id,
            event="approve_idea",
            now=NOW,
        )
        await session.commit()

    async with factory() as session:
        (job,) = await _jobs(session, "script.generate")
    assert job.rate_key == "gemini:gemini-flash-latest"
    assert LIMITS["gemini"].rpm == 7
    assert LIMITS["gemini"].rpd == 3
    monkeypatch.delitem(LIMITS, "gemini", raising=False)


async def test_load_ai_limits_fills_the_limiter_from_settings_at_startup(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:

    monkeypatch.delitem(LIMITS, "gemini", raising=False)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        project_id, _ = await _new_production(session)
        await SettingsService(session).put_layer(Scope.PROJECT, project_id, "ai", {"rpd": 4})
        await session.commit()
    async with factory() as session:
        await load_ai_limits(session)
    assert LIMITS["gemini"].rpd == 4
    monkeypatch.delitem(LIMITS, "gemini", raising=False)
