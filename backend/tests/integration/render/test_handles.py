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


async def test_float_error_does_not_add_a_frame_to_the_lead(tmp_path: Path) -> None:
    # Cabeça de B com in_frame=2 e d/2=6: o cálculo em ponto flutuante dá 4,0000000001 quadros.
    from_s = 2 / 30 - 6 / 30
    args = build_handle_args("clip.mp4", from_s, 12, PROFILE, "out.mp4", is_image=False)

    assert any("tpad=start_mode=clone:start=4:" in arg for arg in args)


async def test_clip_shorter_than_the_window_loops_instead_of_going_empty(tmp_path: Path) -> None:
    source = tmp_path / "clip.mp4"
    out = tmp_path / "loop.mp4"
    await _source(source)  # 1 s de vídeo

    args = build_handle_args(str(source), 2.7, 30, PROFILE, str(out), is_image=False, loop=True)
    await run_checked(args, timeout_s=120)

    assert await count_frames(out) == 30
