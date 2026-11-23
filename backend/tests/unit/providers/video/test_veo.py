"""Veo (F3-T23): custo, limite por produção e adaptador com cliente falso (sem rede)."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from autochannel.jobs.errors import PermanentError
from autochannel.providers.llm.errors import RateLimitedError
from autochannel.providers.video.port import ContentBlockedError, VideoGenHandle, VideoGenRequest
from autochannel.providers.video.veo import (
    VeoConfig,
    VeoProvider,
    check_production_limit,
    estimate_cost,
)

CFG = VeoConfig(model="veo-test-model", clip_seconds=5, price_per_second_usd=0.05)


def _req(seconds: float) -> VideoGenRequest:
    return VideoGenRequest(prompt="a calm lake", duration_s=seconds, width=1280, height=720)


def test_cost_uses_the_short_clip_length() -> None:
    assert estimate_cost(_req(8), CFG) == 0.25  # 5 s efetivos  x  0,05


def test_third_scene_over_the_production_limit_is_blocked() -> None:
    cfg = VeoConfig(
        model="m", clip_seconds=5, price_per_second_usd=0.05, max_seconds_per_production=10
    )
    check_production_limit(already_generated_s=5, new_s=5, cfg=cfg)  # 10 no limite: passa
    with pytest.raises(PermanentError) as error:
        check_production_limit(already_generated_s=10, new_s=5, cfg=cfg)
    assert error.value.code == "video_gen.production_limit"


class _Models:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    def generate_videos(self, **kwargs: Any) -> Any:
        if self.error is not None:
            raise self.error
        return SimpleNamespace(name="operations/123")


class _Operations:
    def __init__(self, operation: Any) -> None:
        self.operation = operation

    def get(self, operation: Any) -> Any:
        return self.operation


class _Files:
    def download(self, file: Any) -> bytes:
        return b"mp4-bytes"


class _Client:
    def __init__(self, models: _Models, operation: Any) -> None:
        self.models = models
        self.operations = _Operations(operation)
        self.files = _Files()


def _done_operation() -> Any:
    video = SimpleNamespace(uri="files/abc")
    return SimpleNamespace(
        done=True,
        error=None,
        response=SimpleNamespace(generated_videos=[SimpleNamespace(video=video)]),
    )


async def test_full_cycle_submit_poll_download(tmp_path: Path) -> None:
    client = _Client(_Models(), _done_operation())
    provider = VeoProvider("test-key-0000", CFG, client_factory=lambda key: client)

    handle = await provider.submit(_req(5))
    status = await provider.poll(handle)
    saved = await provider.download(handle, tmp_path / "veo.mp4")

    assert handle.operation_id == "operations/123"
    assert status.state == "succeeded"
    assert saved.read_bytes() == b"mp4-bytes"


async def test_safety_filter_is_reported_as_content_blocked() -> None:
    operation = SimpleNamespace(
        done=True, error={"message": "blocked by safety filter"}, response=None
    )
    provider = VeoProvider(
        "test-key-0000", CFG, client_factory=lambda key: _Client(_Models(), operation)
    )

    with pytest.raises(ContentBlockedError):
        await provider.poll(VideoGenHandle(provider="veo", operation_id="operations/1"))


async def test_rate_limit_is_mapped_to_rate_limited() -> None:
    error = Exception("quota")
    error.code = 429  # type: ignore[attr-defined]
    provider = VeoProvider(
        "test-key-0000", CFG, client_factory=lambda key: _Client(_Models(error), None)
    )

    with pytest.raises(RateLimitedError):
        await provider.submit(_req(5))
