"""Vídeo por IA (F3-T22, passo 4): cache, orçamento, retomada e bloqueio, com o fake."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.asset import Asset
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.usage_record import UsageRecord
from autochannel.db.repositories import projects
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import video_gen
from autochannel.providers.registry import ProviderRegistry
from autochannel.providers.video.fake import FakeVideoGenProvider
from autochannel.providers.video.port import ContentBlockedError, VideoGenRequest
from autochannel.usage.service import spent_usd

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "videogen.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def _setup(factory: async_sessionmaker) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:  # type: ignore[type-arg]
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        production = Production(
            project_id=project.id,
            working_title="Sono",
            status="PRODUCING",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(production)
        await session.flush()
        script = Script(
            project_id=project.id,
            production_id=production.id,
            version=1,
            kind="long",
            content={},
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(script)
        await session.flush()
        scene = Scene(
            project_id=project.id,
            script_id=script.id,
            position=0,
            section="body",
            narration_text="Uma narração curta.",
            visual_source="ai_video",
            visual_query_en="calm bedroom",
            video_prompt="A calm bedroom at night, soft light",
            target_duration_s=3.0,
            content_hash="x",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(scene)
        await session.commit()
        return project.id, production.id, scene.id


def _use(monkeypatch: pytest.MonkeyPatch, provider: FakeVideoGenProvider) -> None:
    async def fake_video_gen(self: ProviderRegistry, _project: uuid.UUID, _name: object) -> object:
        return provider

    monkeypatch.setattr(ProviderRegistry, "video_gen", fake_video_gen)
    monkeypatch.setattr(video_gen, "POLL_DELAYS", (0.0,))


async def _job_context(
    factory: async_sessionmaker,  # type: ignore[type-arg]
    project_id: uuid.UUID,
    production_id: uuid.UUID,
    scene_id: uuid.UUID,
    root: Path,
) -> tuple[JobContext, dict[str, str]]:
    async with factory() as session:
        job = await enqueue(
            session,
            "assets.generate_video",
            {"production_id": str(production_id), "scene_id": str(scene_id)},
            now=NOW,
            project_id=project_id,
        )
        await session.commit()
        job_id = job.id
    ctx = JobContext(
        job_id,
        "assets.generate_video",
        "test",
        factory,
        project_id=project_id,
        storage_root=root / "storage",
        allow_fake=True,
    )
    return ctx, {"production_id": str(production_id), "scene_id": str(scene_id)}


async def test_generates_a_synthetic_clip_and_repeat_is_free(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, scene_id = await _setup(factory)
    provider = FakeVideoGenProvider(steps=3)
    _use(monkeypatch, provider)
    ctx, payload = await _job_context(factory, project_id, production_id, scene_id, tmp_path)

    first = await video_gen.generate_scene_video(ctx, payload)
    second = await video_gen.generate_scene_video(ctx, payload)

    assert "asset_id" in first
    assert second == {"reused": True, "asset_id": first["asset_id"]}
    assert provider.calls.count("submit") == 1  # o segundo pedido veio do cache
    async with factory() as session:
        asset = await session.get(Asset, uuid.UUID(first["asset_id"]))
    assert asset is not None
    assert asset.source["synthetic"] is True


async def test_budget_refusal_happens_before_submit(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, scene_id = await _setup(factory)
    provider = FakeVideoGenProvider()
    _use(monkeypatch, provider)
    ctx, payload = await _job_context(factory, project_id, production_id, scene_id, tmp_path)

    async def refuse(self: JobContext, name: str, cost: object) -> None:
        raise PermanentError("budget.exceeded", "teto mensal estourado")

    monkeypatch.setattr(JobContext, "require_budget", refuse)

    result = await video_gen.generate_scene_video(ctx, payload)

    assert result["reason"] == "budget.exceeded"  # volta para stock (F3-T27), sem pagar
    assert provider.calls == []


async def test_restart_resumes_the_saved_operation_without_paying_again(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, scene_id = await _setup(factory)
    provider = FakeVideoGenProvider(steps=2)
    _use(monkeypatch, provider)
    ctx, payload = await _job_context(factory, project_id, production_id, scene_id, tmp_path)
    # primeira tentativa: submeteu e caiu antes de terminar (operação gravada no job)
    handle = await provider.submit(
        VideoGenRequest(
            prompt="A calm bedroom at night, soft light",
            duration_s=3.0,
            width=1280,
            height=720,
        )
    )
    async with factory() as session:
        job = await session.get(Job, ctx.job_id)
        assert job is not None
        job.result = {"operation_id": handle.operation_id, "provider": "fake"}
        await session.commit()
    submits_before = provider.calls.count("submit")

    result = await video_gen.generate_scene_video(ctx, payload)

    assert "asset_id" in result
    assert provider.calls.count("submit") == submits_before  # retomou, não pagou de novo


async def test_content_blocked_marks_the_failure_permanently(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, scene_id = await _setup(factory)
    _use(monkeypatch, FakeVideoGenProvider(block=True))
    ctx, payload = await _job_context(factory, project_id, production_id, scene_id, tmp_path)

    with pytest.raises(PermanentError) as error:
        await video_gen.generate_scene_video(ctx, payload)
    assert error.value.code == "video_gen.blocked"
    assert isinstance(error.value, ContentBlockedError)
    async with factory() as session:
        assets = await session.scalar(select(func.count()).select_from(Asset))
    assert assets == 0


async def test_two_scenes_record_two_usage_rows_that_add_up(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Uso por cena (F3-T23, passo 5): cada geração grava um registro e o total fecha."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, scene_id = await _setup(factory)
    async with factory() as session:
        first_scene = await session.get(Scene, scene_id)
        assert first_scene is not None
        second = Scene(
            project_id=project_id,
            script_id=first_scene.script_id,
            position=1,
            section="body",
            narration_text="Outra cena curta.",
            visual_source="ai_video",
            visual_query_en="calm river",
            video_prompt="A calm river at dawn",
            target_duration_s=3.0,
            content_hash="y",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(second)
        await session.commit()
        second_id = second.id

    provider = FakeVideoGenProvider(steps=1)
    _use(monkeypatch, provider)
    for target in (scene_id, second_id):
        ctx, payload = await _job_context(factory, project_id, production_id, target, tmp_path)
        await video_gen.generate_scene_video(ctx, payload)

    one_cost = provider.estimate_cost_usd(
        VideoGenRequest(prompt="x", duration_s=3.0, width=1280, height=720)
    )
    async with factory() as session:
        total = await spent_usd(session, project_id, provider.name, date.today())
        rows = (
            await session.scalars(
                select(UsageRecord).where(
                    UsageRecord.project_id == project_id, UsageRecord.metric == "api_calls"
                )
            )
        ).all()
    assert len(rows) == 2
    assert float(total) == pytest.approx(2 * one_cost, abs=0.01)


async def test_budget_refusal_moves_the_scene_back_to_stock(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sem orçamento, a cena volta para stock e a resolução de stock fica na fila (F3-T27)."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, scene_id = await _setup(factory)
    provider = FakeVideoGenProvider()
    _use(monkeypatch, provider)
    ctx, payload = await _job_context(factory, project_id, production_id, scene_id, tmp_path)

    async def refuse(self: JobContext, name: str, cost: object) -> None:
        raise PermanentError("budget.exceeded", "teto mensal estourado")

    monkeypatch.setattr(JobContext, "require_budget", refuse)

    result = await video_gen.generate_scene_video(ctx, payload)

    assert result == {"fallback": "stock", "reason": "budget.exceeded"}
    assert provider.calls == []  # nada foi pago
    async with factory() as session:
        scene = await session.get(Scene, scene_id)
        resolve_jobs = (
            await session.scalars(select(Job).where(Job.type == "assets.resolve"))
        ).all()
    assert scene is not None
    assert scene.visual_source == "stock"
    assert len(resolve_jobs) == 1
    assert resolve_jobs[0].payload["scene_ids"] == [str(scene_id)]
