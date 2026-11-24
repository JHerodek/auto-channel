"""Miniaturas por clipe (F3-T14, passo 2): 1 por segundo, com FFmpeg real."""

from pathlib import Path

from autochannel.pipeline.proxies import thumbnails_for
from autochannel.render.ffmpeg.run import run_checked


async def test_four_second_clip_gives_four_thumbnails(tmp_path: Path) -> None:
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

    thumbs = await thumbnails_for(clip, tmp_path / "thumbs")

    assert len(thumbs) == 4
