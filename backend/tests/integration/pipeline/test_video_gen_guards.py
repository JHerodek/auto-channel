"""Vídeo por IA (F3-T22/T23): uso gravado no submit, retomada sem nova checagem, cancelamento,
limite de segundos por produção e chave de cache completa."""

import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker
from tests.integration.pipeline.test_video_gen import (
    NOW,
    _job_context,
    _setup,
    _use,
    engine,  # noqa: F401  (fixture reutilizada)
)

from autochannel.db.models.job import Job
from autochannel.db.models.scene import Scene
from autochannel.db.models.usage_record import UsageRecord
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import video_gen
from autochannel.pipeline.script import scene_content_hash
from autochannel.providers.video.fake import FakeVideoGenProvider
from autochannel.providers.video.port import VideoGenRequest, VideoGenStatus
from autochannel.usage.service import record_usage


class FailingPoll(FakeVideoGenProvider):
    async def poll(self, handle):  # type: ignore[no-untyped-def]
        self.calls.append("poll")
        return VideoGenStatus(state="failed", error="boom")


async def _usage(factory: async_sessionmaker, metric: str) -> list[UsageRecord]:  # type: ignore[type-arg]
    async with factory() as session:
        return list(
            (await session.scalars(select(UsageRecord).where(UsageRecord.metric == metric))).all()
        )


async def test_usage_is_recorded_right_after_submit_even_if_the_video_fails(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, scene_id = await _setup(factory)
    _use(monkeypatch, FailingPoll())
    ctx, payload = await _job_context(factory, project_id, production_id, scene_id, tmp_path)

    with pytest.raises(PermanentError):
        await video_gen.generate_scene_video(ctx, payload)

    (calls,) = await _usage(factory, "api_calls")
    (seconds,) = await _usage(factory, "video_seconds")
    assert calls.cost_usd > 0  # o provedor já cobrou quando falhou: o gasto está contado
    assert seconds.quantity == Decimal("3")


async def test_resume_skips_the_budget_check_and_does_not_record_usage_twice(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, scene_id = await _setup(factory)
    provider = FakeVideoGenProvider(steps=2)
    _use(monkeypatch, provider)
    ctx, payload = await _job_context(factory, project_id, production_id, scene_id, tmp_path)
    handle = await provider.submit(
        VideoGenRequest(prompt="x", duration_s=3.0, width=1280, height=720)
    )
    async with factory() as session:
        job = await session.get(Job, ctx.job_id)
        assert job is not None
        job.result = {"operation_id": handle.operation_id, "provider": "fake"}
        await session.commit()

    async def refuse(self: JobContext, name: str, cost: object) -> None:
        raise PermanentError("budget.exceeded", "teto estourado depois do pagamento")

    monkeypatch.setattr(JobContext, "require_budget", refuse)

    result = await video_gen.generate_scene_video(ctx, payload)

    assert "asset_id" in result  # o teto estourou depois de pago: a retomada não é bloqueada
    assert await _usage(factory, "api_calls") == []  # o uso foi gravado na 1ª tentativa


async def test_a_cancelled_job_cancels_the_operation_at_the_provider(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, scene_id = await _setup(factory)
    provider = FakeVideoGenProvider(steps=10_000)
    _use(monkeypatch, provider)
    ctx, payload = await _job_context(factory, project_id, production_id, scene_id, tmp_path)
    async with factory() as session:
        job = await session.get(Job, ctx.job_id)
        assert job is not None
        job.status = "cancelled"
        await session.commit()

    with pytest.raises(PermanentError) as error:
        await video_gen.generate_scene_video(ctx, payload)

    assert error.value.code == "video_gen.cancelled"
    assert "cancel" in provider.calls


async def test_seconds_limit_counts_usage_records_of_the_production(
    engine: AsyncEngine,  # noqa: F811
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, scene_id = await _setup(factory)
    async with factory() as session:
        job = Job(
            project_id=project_id,
            type="assets.generate_video",
            payload={"production_id": str(production_id), "scene_id": str(scene_id)},
            run_after=NOW,
        )
        other = Job(
            project_id=project_id,
            type="assets.generate_video",
            payload={"production_id": str(uuid.uuid4()), "scene_id": str(scene_id)},
            run_after=NOW,
        )
        session.add_all([job, other])
        await session.flush()
        for owner, seconds in ((job, "5"), (other, "7")):
            await record_usage(
                session,
                project_id=project_id,
                provider="veo",
                metric="video_seconds",
                quantity=Decimal(seconds),
                cost_usd=Decimal(0),
                job_id=owner.id,
                occurred_on=NOW.date(),
            )
        await session.commit()

    async with factory() as session:
        used = await video_gen.veo_seconds_used(session, production_id)

    assert used == 5  # só os segundos desta produção


def test_cache_key_changes_with_model_and_workflow() -> None:
    base = video_gen.cache_key_of("p", 3.0, 1280, 720, "comfyui", "wan22@v1")

    assert base != video_gen.cache_key_of("p", 3.0, 1280, 720, "comfyui", "wan22@v2")
    assert base == video_gen.cache_key_of("p", 3.0, 1280, 720, "comfyui", "wan22@v1")


async def test_scene_hash_changes_with_prompt_source_and_provider() -> None:
    scene = Scene(
        section="hook",
        narration_text="n",
        caption_text="c",
        visual_query_en="q",
        target_duration_s=3.0,
        visual_source="ai_video",
        video_prompt="um",
        video_gen_provider="comfyui",
    )
    base = scene_content_hash(scene)

    scene.video_prompt = "dois"
    after_prompt = scene_content_hash(scene)
    scene.video_gen_provider = "veo"
    after_provider = scene_content_hash(scene)
    scene.visual_source = "stock"
    scene.video_prompt = ""
    scene.video_gen_provider = None
    stock = scene_content_hash(scene)

    assert len({base, after_prompt, after_provider, stock}) == 4
