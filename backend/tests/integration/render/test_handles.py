"""Sobras (handles) da junção com FFmpeg real: trecho sempre com `count` quadros (F3-T13)."""

from pathlib import Path

from autochannel.render.ffmpeg.run import run_checked
from autochannel.render.ffmpeg.segment import count_frames
from autochannel.render.ffmpeg.transitions import build_handle_args
from autochannel.render.profile import RenderProfile

PROFILE = RenderProfile(width=640, height=360, fps=30)


async def _source(path: Path) -> None:
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=640x360:rate=30:duration=1",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        timeout_s=120,
    )


async def test_head_starting_before_the_clip_repeats_its_first_frame(tmp_path: Path) -> None:
    source = tmp_path / "clip.mp4"
    out = tmp_path / "head.mp4"
    await _source(source)

    args = build_handle_args(str(source), -0.2, 16, PROFILE, str(out), is_image=False)
    await run_checked(args, timeout_s=120)

    assert await count_frames(out) == 16


async def test_tail_running_past_the_clip_repeats_its_last_frame(tmp_path: Path) -> None:
    source = tmp_path / "clip.mp4"
    out = tmp_path / "tail.mp4"
    await _source(source)

    args = build_handle_args(str(source), 0.9, 16, PROFILE, str(out), is_image=False)
    await run_checked(args, timeout_s=120)

    assert await count_frames(out) == 16


async def test_tail_inside_the_clip_uses_real_frames(tmp_path: Path) -> None:
    source = tmp_path / "clip.mp4"
    out = tmp_path / "inside.mp4"
    await _source(source)

    args = build_handle_args(str(source), 0.4, 16, PROFILE, str(out), is_image=False)
    await run_checked(args, timeout_s=120)

    assert await count_frames(out) == 16
