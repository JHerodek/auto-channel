"""Prévia fiel, tolerância visual (F3-T21): trecho recortado vs render final.

Um trecho que começa no meio de um clipe não é codificado igual ao final
(outro início de GOP), então os quadros não são idênticos. O critério é
PSNR média acima de 40 dB no mesmo intervalo.
"""

import re
from pathlib import Path

from autochannel.render.ffmpeg.run import run_checked
from autochannel.render.ffmpeg.segment import render_segment
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec

PROFILE = RenderProfile(width=640, height=360, fps=30)
MIN_PSNR_DB = 40.0


async def test_trimmed_range_is_visually_the_same_as_the_final_render(tmp_path: Path) -> None:
    clip = tmp_path / "clip.mp4"
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=640x360:rate=30:duration=4",
            "-pix_fmt",
            "yuv420p",
            str(clip),
        ],
        timeout_s=120,
    )
    final_spec = SceneSpec(
        clip_sha256="a" * 64,
        clip_path=clip,
        in_s=0.0,
        motion="fit",
        frame_count=60,
        fps=30,
        clip_duration_s=4.0,
    )
    range_spec = SceneSpec(
        clip_sha256="a" * 64,
        clip_path=clip,
        in_s=1.0,
        motion="fit",
        frame_count=30,
        fps=30,
        clip_duration_s=4.0,
    )
    final = tmp_path / "final.mp4"
    trimmed = tmp_path / "trim.mp4"
    await render_segment(final_spec, PROFILE, final)
    await render_segment(range_spec, PROFILE, trimmed)

    # os quadros 30 a 59 do final, em rgb24 cru, contra os 30 quadros do trecho (mesmo formato)
    frame_bytes = PROFILE.width * PROFILE.height * 3
    raw_final = await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(final),
            "-map",
            "0:v:0",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        timeout_s=300,
    )
    raw_trim = await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(trimmed),
            "-map",
            "0:v:0",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        timeout_s=300,
    )
    final_half = tmp_path / "final-half.raw"
    trim_raw = tmp_path / "trim.raw"
    final_half.write_bytes(raw_final.stdout[30 * frame_bytes : 60 * frame_bytes])
    trim_raw.write_bytes(raw_trim.stdout)
    stats = tmp_path / "psnr.log"
    size = f"{PROFILE.width}x{PROFILE.height}"
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            size,
            "-r",
            str(PROFILE.fps),
            "-i",
            str(final_half),
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            size,
            "-r",
            str(PROFILE.fps),
            "-i",
            str(trim_raw),
            "-lavfi",
            f"psnr=stats_file='{stats.as_posix().replace(':', r'\:')}'",
            "-f",
            "null",
            "-",
        ],
        timeout_s=300,
    )
    values = [
        float(m) for m in re.findall(r"psnr_avg:([0-9.]+)", stats.read_text(encoding="utf-8"))
    ]
    assert len(values) == 30, f"esperava 30 quadros comparados, veio {len(values)}"
    assert sum(values) / len(values) >= MIN_PSNR_DB
