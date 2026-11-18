"""Extrai um quadro de um vídeo como PNG (base das miniaturas), com o FFmpeg fixado."""

from pathlib import Path

from autochannel.render.ffmpeg.run import run_checked


async def extract_frame(video: Path, out_png: Path, *, at_s: float = 0.5) -> Path:
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{at_s:.3f}",
            "-i",
            str(video),
            "-frames:v",
            "1",
            "-y",
            str(out_png),
        ],
        timeout_s=60,
    )
    return out_png
