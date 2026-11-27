"""Fidelidade do trecho por caso (F3-T21): o mesmo quadro do render final, com FFmpeg real.

Cada teste renderiza a cena inteira (o final) e um trecho dela, com o mesmo compilador, e compara
os quadros correspondentes com PSNR. Cobre: Ken Burns com o zoom continuado (imagem aparada no
meio) e clipe de vídeo em loop cujo trecho começa além do fim da fonte.
"""

import asyncio
import re
from pathlib import Path

from autochannel.render.ffmpeg.run import run_checked
from autochannel.render.ffmpeg.segment import render_segment
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec

PROFILE = RenderProfile(width=640, height=360, fps=30)
MIN_PSNR_DB = 40.0


async def _lavfi(path: Path, source: str, *, extra: list[str]) -> None:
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
        timeout_s=300,
    )


async def _psnr_between(
    final: Path, preview: Path, start: int, frames: int, log: Path
) -> list[float]:
    """PSNR quadro a quadro: frames [start, start+frames) do final contra o trecho inteiro."""
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(final),
            "-i",
            str(preview),
            "-filter_complex",
            f"[0:v]trim=start_frame={start}:end_frame={start + frames},setpts=PTS-STARTPTS[a];"
            f"[1:v]setpts=PTS-STARTPTS[b];[a][b]psnr=stats_file='"
            f"{log.as_posix().replace(':', r'\:')}'",
            "-f",
            "null",
            "-",
        ],
        timeout_s=900,
    )
    text = await asyncio.to_thread(log.read_text, encoding="utf-8")
    return [float(m) for m in re.findall(r"psnr_avg:([0-9.]+)", text)]


async def test_ken_burns_zoom_continues_into_a_trimmed_image(tmp_path: Path) -> None:
    """Imagem de 2 s; o trecho começa 1 s dentro dela. O zoom tem de seguir o do final, não
    recomeçar em 1.0 (o que faria o movimento inteiro em 1 s)."""
    image = tmp_path / "still.png"
    await _lavfi(image, "testsrc2=size=640x360", extra=["-frames:v", "1"])
    full = SceneSpec(
        clip_sha256="b" * 64,
        clip_path=image,
        in_s=0.0,
        motion="ken_burns",
        frame_count=60,
        fps=30,
        clip_duration_s=0.0,
    )
    trimmed = SceneSpec(
        clip_sha256="b" * 64,
        clip_path=image,
        in_s=0.0,
        motion="ken_burns",
        frame_count=30,
        fps=30,
        clip_duration_s=0.0,
        zoom_head=30,
        zoom_total=60,
    )
    final, preview = tmp_path / "final.mp4", tmp_path / "preview.mp4"
    await render_segment(full, PROFILE, final)
    await render_segment(trimmed, PROFILE, preview)

    values = await _psnr_between(final, preview, 30, 30, tmp_path / "psnr.log")
    assert len(values) == 30
    assert sum(values) / len(values) >= MIN_PSNR_DB


async def test_looped_clip_that_starts_past_its_source_matches_the_final(tmp_path: Path) -> None:
    """Fonte de 1 s (30 quadros) numa cena de 2 s (loop). O trecho começa no quadro 45 da cena:
    a posição dentro da fonte tem de voltar ao início, como no final (quadro p mod 30)."""
    clip = tmp_path / "clip.mp4"
    await _lavfi(clip, "testsrc=size=640x360:rate=30:duration=1", extra=["-pix_fmt", "yuv420p"])
    full = SceneSpec(
        clip_sha256="c" * 64,
        clip_path=clip,
        in_s=0.0,
        motion="fit",
        frame_count=90,  # 3 s: cobre o trecho de 45 a 75 com o laço
        fps=30,
        clip_duration_s=1.0,
    )
    # o trecho entra no laço na posição da cena (45 quadros = 1,5 s), como o final faz
    looped = SceneSpec(
        clip_sha256="c" * 64,
        clip_path=clip,
        in_s=1.5,
        motion="fit",
        frame_count=30,
        fps=30,
        clip_duration_s=1.0,
    )
    final, preview = tmp_path / "final.mp4", tmp_path / "preview.mp4"
    await render_segment(full, PROFILE, final)
    await render_segment(looped, PROFILE, preview)

    values = await _psnr_between(final, preview, 45, 30, tmp_path / "psnr.log")
    assert len(values) == 30
    assert sum(values) / len(values) >= MIN_PSNR_DB
