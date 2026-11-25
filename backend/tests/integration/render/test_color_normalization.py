"""Cor normalizada em todo segmento e junção (ADR-004): BT.709, faixa limitada e `yuv420p`.

Antes, o segmento herdava as tags da fonte (bt470bg/tv, bt709/pc ou nenhuma). Na montagem, a troca
de tag no meio do vídeo fazia o FFmpeg reiniciar o filtergraph (o `trim` do corte de trecho
recomeçava a contagem) e as tags misturadas iam parar no MP4 final.
"""

import asyncio
import re
from pathlib import Path
from typing import Any

from autochannel.render.ffmpeg.run import ffprobe_json, run_checked
from autochannel.render.ffmpeg.segment import count_frames, render_segment
from autochannel.render.ffmpeg.transitions import build_handle_args, build_junction_args
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec

FPS = 30
FRAMES = 20
EXPECTED = {
    "pix_fmt": "yuv420p",
    "color_range": "tv",
    "color_space": "bt709",
    "color_primaries": "bt709",
    "color_transfer": "bt709",
}
PROFILE = RenderProfile(width=640, height=360, fps=FPS)
# Conversão de matriz e faixa certa: o mesmo quadro de origem sai igual (só perdas do encode).
# Só trocar a tag sem converter dá ~24-26 dB (cores lavadas ou saturadas).
MIN_SAME_PICTURE_PSNR_DB = 38.0


def _spec(clip: Path, *, motion: str = "fit", seconds: float = 1.0) -> SceneSpec:
    return SceneSpec(
        clip_sha256="d" * 64,
        clip_path=clip,
        in_s=0.0,
        motion=motion,  # type: ignore[arg-type]
        frame_count=FRAMES,
        fps=FPS,
        clip_duration_s=seconds,
    )


async def _color(path: Path) -> dict[str, Any]:
    probe = await ffprobe_json(path)
    video = next(s for s in probe["streams"] if s["codec_type"] == "video")
    return {key: video.get(key) for key in EXPECTED}


async def _psnr(a: Path, b: Path) -> float:
    # Mesma tag forçada nas duas entradas: o FFmpeg 8 converteria uma para a cor da outra antes
    # do `psnr`, e o teste compararia a imagem colorimétrica, não os valores gravados.
    same_tags = "setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv"
    graph = f"[0:v]{same_tags}[a];[1:v]{same_tags}[b];[a][b]psnr"
    done = await run_checked(
        ["-hide_banner", "-i", str(a), "-i", str(b), "-lavfi", graph, "-f", "null", "-"],
        timeout_s=120,
    )
    match = re.search(r"average:(\S+)", done.stderr_tail)
    assert match is not None, done.stderr_tail
    return min(float(match.group(1)), 100.0)


async def test_scene_segments_leave_with_the_same_color_tags_whatever_the_source(
    tmp_path: Path,
    clip_bt601_tv: Path,
    clip_bt709_pc: Path,
    clip_untagged: Path,
    clip_image: Path,
) -> None:
    outputs = {
        "bt601_tv": (clip_bt601_tv, "fit"),
        "bt709_pc": (clip_bt709_pc, "fit"),
        "untagged": (clip_untagged, "fit"),
        "image": (clip_image, "ken_burns"),
    }
    for name, (clip, motion) in outputs.items():
        out = tmp_path / f"{name}.mp4"
        await render_segment(_spec(clip, motion=motion), PROFILE, out)
        assert await _color(out) == EXPECTED, name


async def test_vertical_segment_is_normalized_too(tmp_path: Path, clip_bt709_pc: Path) -> None:
    out = tmp_path / "vertical.mp4"
    profile = RenderProfile(width=360, height=640, fps=FPS)

    await render_segment(_spec(clip_bt709_pc), profile, out, vertical_mode="blur_bg")

    assert await _color(out) == EXPECTED


async def test_the_pixels_are_converted_not_only_retagged(
    tmp_path: Path, clip_bt601_tv: Path, clip_bt709_pc: Path, clip_untagged: Path
) -> None:
    """As três fontes vêm do mesmo quadro RGB: têm de bater com ele convertido direto em BT.709."""
    reference = tmp_path / "reference.mp4"
    await run_checked(
        [
            *["-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi"],
            *["-i", "testsrc2=size=640x360:rate=30:duration=1"],
            *["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"],
            *["-frames:v", str(FRAMES), "-c:v", "libx264", "-crf", "10", str(reference)],
        ],
        timeout_s=120,
    )
    sources = {"bt601_tv": clip_bt601_tv, "bt709_pc": clip_bt709_pc, "untagged": clip_untagged}
    for name, clip in sources.items():
        out = tmp_path / f"{name}.mp4"
        await render_segment(_spec(clip), PROFILE, out)
        assert await _psnr(out, reference) >= MIN_SAME_PICTURE_PSNR_DB, name


async def test_junction_and_its_handles_are_normalized(
    tmp_path: Path, clip_bt601_tv: Path, clip_bt709_pc: Path
) -> None:
    tail, head, out = tmp_path / "tail.mp4", tmp_path / "head.mp4", tmp_path / "j.mp4"
    d = 8
    for clip, handle, start in ((clip_bt601_tv, tail, 0.5), (clip_bt709_pc, head, 0.0)):
        args = build_handle_args(str(clip), start, d, PROFILE, str(handle), is_image=False)
        await run_checked(args, timeout_s=120)
        assert await _color(handle) == EXPECTED

    await run_checked(
        build_junction_args(str(tail), str(head), str(out), "fade", d, PROFILE), timeout_s=120
    )

    assert await _color(out) == EXPECTED
    assert await count_frames(out) == d


async def test_mixed_sources_concatenate_without_resetting_the_filtergraph(
    tmp_path: Path, clip_bt601_tv: Path, clip_bt709_pc: Path, clip_untagged: Path
) -> None:
    """Concat `-c copy` + `trim` por quadro SEM `-reinit_filter 0`: a contagem não recomeça."""
    segments = []
    for index, clip in enumerate([clip_untagged, clip_bt601_tv, clip_bt709_pc, clip_untagged]):
        out = tmp_path / f"seg-{index}.mp4"
        await render_segment(_spec(clip), PROFILE, out)
        segments.append(out)
    listing = tmp_path / "list.txt"
    text = "".join(f"file '{p.name}'\n" for p in segments)
    await asyncio.to_thread(listing.write_text, text, encoding="utf-8")
    joined, cut = tmp_path / "joined.mp4", tmp_path / "cut.mp4"
    base = ["-hide_banner", "-loglevel", "error", "-y"]
    await run_checked(
        [*base, "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(joined)],
        timeout_s=120,
    )
    assert await count_frames(joined) == 4 * FRAMES

    first, count = 10, 2 * FRAMES + 15  # atravessa duas trocas de fonte
    await run_checked(
        [
            *base,
            "-i",
            str(joined),
            "-vf",
            f"trim=start_frame={first}:end_frame={first + count},setpts=PTS-STARTPTS",
            *PROFILE.normalization_args(),
            str(cut),
        ],
        timeout_s=120,
    )

    assert await count_frames(cut) == count
    assert await _color(joined) == EXPECTED  # o MP4 montado sai com uma tag só
