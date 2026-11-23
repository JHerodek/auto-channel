"""Segmento de junção com FFmpeg real (F3-T13, passos 2 e 4): sai com exatamente `d` quadros."""

from pathlib import Path

from autochannel.render.ffmpeg.run import run_checked
from autochannel.render.ffmpeg.segment import count_frames
from autochannel.render.ffmpeg.transitions import build_junction_args
from autochannel.render.profile import RenderProfile


async def _clip(path: Path, source: str) -> None:
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            source,
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        timeout_s=120,
    )


async def test_fade_junction_has_exactly_d_frames(tmp_path: Path) -> None:
    a_tail = tmp_path / "a.mp4"
    b_head = tmp_path / "b.mp4"
    await _clip(a_tail, "testsrc=size=640x360:rate=30:duration=0.5333333")
    await _clip(b_head, "color=c=red:size=640x360:rate=30:duration=0.5333333")
    out = tmp_path / "junction.mp4"
    profile = RenderProfile(width=640, height=360, fps=30)

    args = build_junction_args(str(a_tail), str(b_head), str(out), "fade", 16, profile)
    await run_checked(args, timeout_s=120)

    assert await count_frames(out) == 16
