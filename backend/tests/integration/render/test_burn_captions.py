"""Legenda queimada no segmento real (F1-T18): o quadro do meio muda com a legenda."""

import hashlib
from pathlib import Path

from autochannel.render.captions import Cue, write_ass
from autochannel.render.ffmpeg.run import run_checked
from autochannel.render.ffmpeg.segment import count_frames, render_segment
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec

FRAMES = 90  # 3 s a 30 fps
FONTS_DIR = Path(__file__).resolve().parents[3] / "src" / "autochannel" / "render" / "fonts"


def _spec(clip: Path) -> SceneSpec:
    return SceneSpec(
        clip_sha256="c" * 64,
        clip_path=clip,
        in_s=0.0,
        motion="fit",
        frame_count=FRAMES,
        fps=30,
        clip_duration_s=3.0,
    )


async def _middle_frame_digest(path: Path) -> str:
    done = await run_checked(
        [
            "-v",
            "error",
            "-ss",
            "1.5",
            "-i",
            str(path),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ],
        timeout_s=60,
    )
    return hashlib.sha256(done.stdout).hexdigest()


async def test_caption_changes_the_middle_frame(tmp_path: Path, clip_video_3s: Path) -> None:
    profile = RenderProfile()
    plain = tmp_path / "plain.mp4"
    captioned = tmp_path / "captioned.mp4"
    ass = tmp_path / "captions.ass"
    ass.write_text(write_ass([Cue(0.5, 2.5, "Olá, tudo bem com você?")], profile), encoding="utf-8")

    await render_segment(_spec(clip_video_3s), profile, plain)
    await render_segment(_spec(clip_video_3s), profile, captioned, ass=ass, fonts_dir=FONTS_DIR)

    assert await count_frames(captioned) == FRAMES
    assert await _middle_frame_digest(captioned) != await _middle_frame_digest(plain)
