import sys
from pathlib import Path

from PIL import Image

from autochannel.render.captions import Cue, write_ass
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


async def test_in_point_near_the_clip_end_still_fills_the_scene_by_looping(tmp_path: Path) -> None:
    clip = tmp_path / "clip.mp4"
    await _lavfi(clip, "testsrc=size=640x360:rate=30:duration=3", "-pix_fmt", "yuv420p")
    scene = SceneSpec(
        clip_sha256="c" * 64,
        clip_path=clip,
        in_s=2.0,
        motion="fit",
        frame_count=90,
        fps=30,
        clip_duration_s=3.0,
    )
    out = tmp_path / "segment.mp4"

    await render_segment(scene, RenderProfile(), out)

    assert await count_frames(out) == 90


async def test_ken_burns_crops_a_square_image_instead_of_squashing_it(tmp_path: Path) -> None:
    # Quadrado azul com uma faixa vermelha só nas 60 linhas de cima. Cortado em 16:9 (faixa
    # central), o topo do quadro fica azul; achatado (bug), o topo ficaria vermelho.
    image = tmp_path / "sq.png"
    picture = Image.new("RGB", (400, 400), (0, 0, 255))
    picture.paste((255, 0, 0), (0, 0, 400, 60))
    picture.save(image)
    out = tmp_path / "kb.mp4"

    await render_segment(_spec(image, clip_seconds=0, motion="ken_burns"), RenderProfile(), out)

    top = await run_checked(
        [
            "-v",
            "error",
            "-i",
            str(out),
            "-frames:v",
            "1",
            "-vf",
            "crop=16:16:640:0,scale=1:1,format=rgb24",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        timeout_s=60,
    )
    red, _green, blue = top.stdout[:3]
    assert blue > red


async def test_captions_path_with_filter_separators_is_escaped(tmp_path: Path) -> None:
    clip = tmp_path / "clip.mp4"
    await _lavfi(clip, "testsrc=size=640x360:rate=30:duration=2", "-pix_fmt", "yuv420p")
    # ":" is not a valid filename character on Windows, but it is the main filter separator.
    folder = tmp_path / ("b,c;d'e[f]=g" if sys.platform == "win32" else "a:b,c;d'e[f]=g")
    folder.mkdir()
    ass = folder / "seg.ass"
    ass.write_text(write_ass([Cue(0.0, 1.0, "Oi")], RenderProfile()), encoding="utf-8")
    out = tmp_path / "segment.mp4"

    await render_segment(
        _spec(clip, clip_seconds=2.0), RenderProfile(), out, ass=ass, fonts_dir=folder
    )

    assert await count_frames(out) == FRAMES
