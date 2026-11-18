from pathlib import Path

from autochannel.render.ffmpeg.run import run_checked
from autochannel.render.ffmpeg.segment import count_frames, render_segment
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec

# 47 quadros a 30 fps: não é múltiplo de 30, então pega sobra ou falta de quadro.
FRAMES = 47


async def _lavfi(path: Path, source: str, *extra: str) -> None:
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
            *extra,
            str(path),
        ],
        timeout_s=120,
    )


def _spec(clip: Path, *, clip_seconds: float, motion: str = "fit") -> SceneSpec:
    return SceneSpec(
        clip_sha256="c" * 64,
        clip_path=clip,
        in_s=0.0,
        motion=motion,  # type: ignore[arg-type]
        frame_count=FRAMES,
        fps=30,
        clip_duration_s=clip_seconds,
    )


async def test_fit_segment_has_exactly_the_scene_frames(tmp_path: Path) -> None:
    clip = tmp_path / "clip.mp4"
    await _lavfi(clip, "testsrc=size=640x360:rate=30:duration=2", "-pix_fmt", "yuv420p")
    out = tmp_path / "segment.mp4"

    await render_segment(_spec(clip, clip_seconds=2.0), RenderProfile(), out)

    assert await count_frames(out) == FRAMES


async def test_short_clip_is_looped_to_the_exact_frame_count(tmp_path: Path) -> None:
    clip = tmp_path / "short.mp4"
    await _lavfi(clip, "testsrc=size=640x360:rate=30:duration=0.5", "-pix_fmt", "yuv420p")
    out = tmp_path / "looped.mp4"

    await render_segment(_spec(clip, clip_seconds=0.5), RenderProfile(), out)

    assert await count_frames(out) == FRAMES


async def test_image_with_ken_burns_has_exactly_the_scene_frames(tmp_path: Path) -> None:
    image = tmp_path / "foto.jpg"
    await _lavfi(image, "testsrc=size=800x600:rate=1", "-frames:v", "1")
    out = tmp_path / "kb.mp4"

    await render_segment(_spec(image, clip_seconds=0, motion="ken_burns"), RenderProfile(), out)

    assert await count_frames(out) == FRAMES
