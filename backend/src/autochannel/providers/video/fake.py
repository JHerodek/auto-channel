"""Fake de vídeo por IA (F3-T22): `pending` → `running` → `succeeded` e um clipe `testsrc2` real."""

import uuid
from dataclasses import dataclass, field
from pathlib import Path

from autochannel.providers.video.port import (
    ContentBlockedError,
    VideoGenHandle,
    VideoGenRequest,
    VideoGenStatus,
)
from autochannel.render.ffmpeg.binaries import ffmpeg_path
from autochannel.render.ffmpeg.run import run_checked

FAKE_PRICE_PER_SECOND = 0.05


@dataclass
class FakeVideoGenProvider:
    name: str = "fake"
    steps: int = 3  # quantos `poll` até `succeeded`
    price_per_second: float = FAKE_PRICE_PER_SECOND
    block: bool = False  # True: o filtro de segurança recusa o prompt
    calls: list[str] = field(default_factory=list)
    _polls: dict[str, int] = field(default_factory=dict)
    _durations: dict[str, float] = field(default_factory=dict)

    def estimate_cost_usd(self, req: VideoGenRequest) -> float:
        return round(req.duration_s * self.price_per_second, 4)

    async def submit(self, req: VideoGenRequest) -> VideoGenHandle:
        self.calls.append("submit")
        if self.block:
            raise ContentBlockedError()
        operation = uuid.uuid4().hex
        self._polls[operation] = 0
        self._durations[operation] = req.duration_s
        return VideoGenHandle(provider=self.name, operation_id=operation)

    async def poll(self, handle: VideoGenHandle) -> VideoGenStatus:
        self.calls.append("poll")
        count = self._polls.get(handle.operation_id, 0) + 1
        self._polls[handle.operation_id] = count
        if count < self.steps:
            return VideoGenStatus(
                state="running" if count > 1 else "pending", progress=count / self.steps
            )
        return VideoGenStatus(state="succeeded", progress=1.0)

    async def download(self, handle: VideoGenHandle, dest: Path) -> Path:
        self.calls.append("download")
        return await _testsrc_clip(dest, self._duration_of(handle))

    async def cancel(self, handle: VideoGenHandle) -> None:
        self.calls.append("cancel")
        self._polls.pop(handle.operation_id, None)

    def _duration_of(self, handle: VideoGenHandle) -> float:
        return float(self._durations.get(handle.operation_id, 2.0))


async def _testsrc_clip(dest: Path, seconds: float) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size=640x360:rate=30:duration={seconds}",
            "-pix_fmt",
            "yuv420p",
            str(dest),
        ],
        timeout_s=120,
        binary=ffmpeg_path(),
    )
    return dest
