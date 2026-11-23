"""Textos sobrepostos com FFmpeg real (F3-T12, passo 4): o texto aparece e some no tempo certo."""

from pathlib import Path

from PIL import Image

from autochannel.render.captions import write_ass
from autochannel.render.ffmpeg.run import run_checked
from autochannel.render.ffmpeg.segment import render_segment
from autochannel.render.overlays import OverlayCue
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec

PROFILE = RenderProfile(width=640, height=360, fps=30)
FRAMES = 60  # 2 s a 30 fps


async def _clip(path: Path) -> None:
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=0x3060a0:size=640x360:rate=30:duration=2",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        timeout_s=120,
    )


async def _frame_pixels(video: Path, index: int, out: Path) -> bytes:
    """Pixels do quadro `index` (seek exato por tempo, um quadro de saída)."""
    seconds = index / PROFILE.fps
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-ss",
            f"{seconds:.4f}",
            "-i",
            str(video),
            "-frames:v",
            "1",
            str(out),
        ],
        timeout_s=60,
    )
    with Image.open(out) as image:
        return image.convert("RGB").tobytes()


def _strong_diffs(a: bytes, b: bytes) -> int:
    """Bytes que mudam mais de 40 níveis: o texto aparece aqui; o ruído do x264 não passa disso."""
    return sum(1 for x, y in zip(a, b, strict=True) if abs(x - y) > 40)


def _spec(clip: Path, overlays: tuple[OverlayCue, ...]) -> SceneSpec:
    return SceneSpec(
        clip_sha256="e" * 64,
        clip_path=clip,
        in_s=0.0,
        motion="fit",
        frame_count=FRAMES,
        fps=PROFILE.fps,
        clip_duration_s=2.0,
        overlays=overlays,
    )


async def test_overlay_shows_inside_its_window_and_not_after(tmp_path: Path) -> None:
    clip = tmp_path / "clip.mp4"
    await _clip(clip)
    overlay = OverlayCue(start_s=0.0, end_s=1.0, text="Dica 1", preset="title")
    ass = tmp_path / "overlay.ass"
    ass.write_text(write_ass([], PROFILE, overlays=[overlay]), encoding="utf-8")
    with_text = tmp_path / "with-text.mp4"
    plain = tmp_path / "plain.mp4"

    await render_segment(_spec(clip, (overlay,)), PROFILE, with_text, ass=ass)
    await render_segment(_spec(clip, ()), PROFILE, plain)

    inside_with = await _frame_pixels(with_text, 15, tmp_path / "a.png")
    inside_plain = await _frame_pixels(plain, 15, tmp_path / "b.png")
    after_with = await _frame_pixels(with_text, 50, tmp_path / "c.png")
    after_plain = await _frame_pixels(plain, 50, tmp_path / "d.png")
    # x264 é com perda: o mesmo quadro sem texto muda poucas unidades em alguns bytes. Por isso
    # a comparação conta diferenças fortes, não sha256 (desvio da ficha, F3-T12).
    assert _strong_diffs(inside_with, inside_plain) > 500  # quadro 15 (0,5 s): texto presente
    assert _strong_diffs(after_with, after_plain) == 0  # quadro 50 (1,67 s): texto já saiu
