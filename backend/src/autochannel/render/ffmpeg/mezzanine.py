"""Mezzanine: recorte leve de um clipe de stock para o perfil de render.

Recorta só o necessário (duração da cena + 1 s) e re-codifica, porque `-c copy` não corta com
precisão fora de keyframes. O original baixado é apagado por quem chama.
"""

from pathlib import Path

from autochannel.render.ffmpeg.run import run_checked

MARGIN_S = 1.0


async def build_mezzanine(
    src: Path,
    dest: Path,
    *,
    scene_seconds: float,
    width: int,
    height: int,
    timeout_s: float = 300,
) -> Path:
    scale_crop = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}"
    )
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(src),
            "-t",
            f"{scene_seconds + MARGIN_S:.3f}",
            "-an",
            "-c:v",
            "libx264",
            "-crf",
            "18",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-vf",
            scale_crop,
            "-y",
            str(dest),
        ],
        timeout_s=timeout_s,
    )
    return dest
