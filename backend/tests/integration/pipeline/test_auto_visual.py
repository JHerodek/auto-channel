"""Cenas de IA no `assets.resolve` (F3-T09, F3-T22, F3-T27): cada uma ganha o job certo."""

import uuid
from pathlib import Path

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker
from tests.integration.pipeline.test_assets_resolve import (
    CountingStock,
    _ctx,
    _patch_stock,
    _setup,
    engine,  # noqa: F401  (fixture reutilizada)
)

from autochannel.db.models.job import Job
from autochannel.db.models.scene import Scene
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import ai_scenes, video_gen
from autochannel.pipeline import assets as assets_job
from autochannel.providers.registry import ProviderRegistry
from autochannel.providers.video.fake import FakeVideoGenProvider
from autochannel.settings.registry import Scope
from autochannel.settings.service import SettingsService

VEO_ONLY = {
    "enabled": True,
    "preferred": ["veo"],
    "auto_scenes": ["hook"],
    "veo": {"model": "modelo-teste"},
}
COMFY_FIRST = {"enabled": True, "preferred": ["comfyui", "veo"], "veo": {"model": "modelo-teste"}}


async def _prepare(
    engine: AsyncEngine,  # noqa: F811
    *,
    sources: list[str],
    sections: list[str] | None = None,
    video_gen_settings: dict[str, object] | None = None,
) -> tuple[uuid.UUID, uuid.UUID, list[uuid.UUID]]:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, scene_ids = await _setup(factory, ["a calm room"] * len(sources))
    async with factory() as session:
        for index, scene_id in enumerate(scene_ids):
            await session.execute(
                update(Scene)
                .where(Scene.id == scene_id)
                .values(
                    visual_source=sources[index],
                    section=(sections or ["body"] * len(sources))[index],
                    visual_prompt="uma sala calma",
                    content_hash=f"hash-{index}",
                )
            )
        if video_gen_settings is not None:
            await SettingsService(session).put_layer(
                Scope.PROJECT, project_id, "video_gen", video_gen_settings
            )
        await session.commit()
    return project_id, production_id, scene_ids


async def _jobs(engine: AsyncEngine, job_type: str) -> list[Job]:  # noqa: F811
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        return list((await session.scalars(select(Job).where(Job.type == job_type))).all())


async def test_ai_image_scene_gets_a_rate_limited_idempotent_job(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_id, production_id, scene_ids = await _prepare(engine, sources=["ai_image", "stock"])
    _patch_stock(monkeypatch, CountingStock())
    factory = async_sessionmaker(engine, expire_on_commit=False)
    ctx = _ctx(factory, project_id, tmp_path)

    first = await assets_job.resolve_assets(ctx, {"production_id": str(production_id)})
    await assets_job.resolve_assets(ctx, {"production_id": str(production_id)})

    assert first["ai_images"] == 1
    assert first["resolved"] == 1  # a cena de stock segue pelo caminho normal
    (job,) = await _jobs(engine, "assets.generate_image")
    assert job.rate_key == "gemini-image:default"
    assert job.payload["scene_id"] == str(scene_ids[0])


async def test_image_limit_is_registered() -> None:
    from autochannel.jobs.ratelimit import get_limits

    assert get_limits("gemini-image:default").concurrency == 1


async def test_ai_video_scene_free_provider_gets_a_gpu_job_but_paid_waits(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_id, production_id, scene_ids = await _prepare(
        engine, sources=["ai_video", "ai_video"], video_gen_settings=COMFY_FIRST
    )
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        await session.execute(
            update(Scene).where(Scene.id == scene_ids[0]).values(video_gen_provider="comfyui")
        )
        await session.execute(
            update(Scene).where(Scene.id == scene_ids[1]).values(video_gen_provider="veo")
        )
        await session.commit()
    _patch_stock(monkeypatch, CountingStock())

    result = await assets_job.resolve_assets(
        _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
    )

    (job,) = await _jobs(engine, "assets.generate_video")
    assert job.payload["scene_id"] == str(scene_ids[0])
    assert job.rate_key == "comfyui:local"
    assert job.required_capability == "gpu"
    assert result["awaiting_confirmation"] == 1  # o Veo só sai pelo "Gerar" com custo confirmado


async def _auto_scene(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    settings: dict[str, object],
    *,
    comfy_up: bool,
) -> tuple[Scene, list[Job], dict[str, int]]:
    project_id, production_id, scene_ids = await _prepare(
        engine, sources=["stock", "stock"], sections=["hook", "body"], video_gen_settings=settings
    )
    _patch_stock(monkeypatch, CountingStock())

    async def reachable(_cfg: object) -> bool:
        return comfy_up

    monkeypatch.setattr(ai_scenes, "_comfy_reachable", reachable)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    result = await assets_job.resolve_assets(
        _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
    )
    async with factory() as session:
        hook = await session.get(Scene, scene_ids[0])
    assert hook is not None
    return hook, await _jobs(engine, "assets.generate_video"), result


async def test_hook_goes_to_comfyui_when_it_is_up(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hook, jobs, result = await _auto_scene(
        engine, tmp_path, monkeypatch, COMFY_FIRST, comfy_up=True
    )

    assert hook.visual_source == "ai_video"
    assert hook.video_gen_provider == "comfyui"
    assert [job.payload["auto"] for job in jobs] == [True]
    assert result["resolved"] == 1  # só o corpo foi para stock


async def test_veo_is_never_automatic_without_the_paid_opt_in(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hook, jobs, result = await _auto_scene(engine, tmp_path, monkeypatch, VEO_ONLY, comfy_up=False)

    assert hook.visual_source == "stock"
    assert jobs == []
    assert result["resolved"] == 2


async def test_veo_is_automatic_with_the_opt_in_and_budget(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = {**VEO_ONLY, "auto_paid": True}

    hook, jobs, _ = await _auto_scene(engine, tmp_path, monkeypatch, settings, comfy_up=False)

    assert hook.visual_source == "ai_video"
    assert hook.video_gen_provider == "veo"
    (job,) = jobs
    assert job.rate_key is not None
    assert job.rate_key.startswith("veo:")


async def test_veo_stays_out_when_the_cap_is_too_low(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = {**VEO_ONLY, "auto_paid": True, "veo": {"model": "m", "monthly_cap_usd": 0.01}}

    hook, jobs, _ = await _auto_scene(engine, tmp_path, monkeypatch, settings, comfy_up=False)

    assert hook.visual_source == "stock"
    assert jobs == []


async def test_failed_automatic_video_falls_back_to_stock(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hook, (job,), _ = await _auto_scene(engine, tmp_path, monkeypatch, COMFY_FIRST, comfy_up=True)

    async def blocked(self: ProviderRegistry, _project: uuid.UUID, _name: object) -> object:
        return FakeVideoGenProvider(block=True)

    monkeypatch.setattr(ProviderRegistry, "video_gen", blocked)
    monkeypatch.setattr(video_gen, "POLL_DELAYS", (0.0,))
    factory = async_sessionmaker(engine, expire_on_commit=False)
    ctx = JobContext(
        job.id,
        "assets.generate_video",
        "test",
        factory,
        project_id=hook.project_id,
        storage_root=tmp_path / "storage",
        allow_fake=True,
    )

    result = await video_gen.generate_scene_video(ctx, job.payload)

    assert result == {"fallback": "stock", "reason": "video_gen.blocked"}
    async with factory() as session:
        scene = await session.get(Scene, hook.id)
        stored = await session.get(Job, job.id)
    assert scene is not None
    assert scene.visual_source == "stock"
    assert stored is not None
    assert stored.progress_message == "Vídeo por IA indisponível; usando stock"
