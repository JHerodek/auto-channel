"""Render real do Short 9:16 com o FFmpeg fixado (F3-T01, passo 5).

Clipes de teste gerados com `lavfi`: nenhuma mídia real entra no repositório.
"""

from pathlib import Path

import pytest

from autochannel.render.ffmpeg.run import ffprobe_json, run_checked
from autochannel.render.ffmpeg.segment import count_frames, render_segment
from autochannel.render.profile import RenderProfile
from autochannel.render.reframe import VERTICAL_MODES
from autochannel.render.scene_spec import SceneSpec

VERTICAL = RenderProfile(width=720, height=1280, fps=30)
FRAMES = 47  # não é múltiplo de 30: pega sobra ou falta de quadro


async def _lavfi(path: Path, source: str) -> None:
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


def _spec(clip: Path) -> SceneSpec:
    return SceneSpec(
        clip_sha256="d" * 64,
        clip_path=clip,
        in_s=0.0,
        motion="fit",
        frame_count=FRAMES,
        fps=30,
        clip_duration_s=2.0,
    )


@pytest.mark.parametrize("mode", VERTICAL_MODES)
async def test_vertical_segment_is_720_by_1280_with_exact_frames(tmp_path: Path, mode: str) -> None:
    clip = tmp_path / "landscape.mp4"
    await _lavfi(clip, "testsrc=size=640x360:rate=30:duration=2")
    out = tmp_path / f"short-{mode}.mp4"

    await render_segment(_spec(clip), VERTICAL, out, vertical_mode=mode)

    probe = await ffprobe_json(out)
    video = next(s for s in probe["streams"] if s["codec_type"] == "video")
    assert (int(video["width"]), int(video["height"])) == (720, 1280)
    assert video["r_frame_rate"] == "30/1"
    assert await count_frames(out) == FRAMES


async def test_blur_background_has_no_black_side_bars(tmp_path: Path) -> None:
    """Fundo borrado: as bordas laterais não ficam pretas (o `bg` preenche a tela)."""
    clip = tmp_path / "landscape.mp4"
    await _lavfi(clip, "color=c=white:size=640x360:rate=30:duration=2")
    out = tmp_path / "blur.mp4"

    await render_segment(_spec(clip), VERTICAL, out, vertical_mode="blur_bg")

    frame = tmp_path / "edge.png"
    await run_checked(
        ["-hide_banner", "-loglevel", "error", "-y", "-i", str(out), "-frames:v", "1", str(frame)],
        timeout_s=60,
    )
    assert frame.exists()
    from PIL import Image

    with Image.open(frame) as image:
        pixel = image.convert("RGB").getpixel((2, 640))
    assert isinstance(pixel, tuple)
    left_edge = pixel
    # Fundo branco esticado e borrado: a borda esquerda não é preta.
    assert min(left_edge) > 128
