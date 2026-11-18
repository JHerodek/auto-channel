"""Concatenação sem desvio: 15 segmentos de quadros irregulares viram 790 quadros exatos.

É o que prova ADR-004 na prática: cada segmento tem o número exato de quadros, então a soma bate
sem arredondamento acumulado, e o `-c copy` não introduz salto de timestamp.
"""

import asyncio
from pathlib import Path

from autochannel.render.ffmpeg.run import ffprobe_json, run_checked
from autochannel.render.ffmpeg.segment import count_frames, render_segment
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec

FRAME_COUNTS = [47, 61, 30, 99, 12, 75, 33, 58, 41, 90, 27, 64, 18, 83, 52]
FPS = 30
TOTAL = 790
VFR_DURATION_S = 3.375  # clip_video_vfr: 45 quadros a 30 fps + 45 a 24 fps


def _segment_specs(clip_3s: Path, clip_vfr: Path) -> list[SceneSpec]:
    specs: list[SceneSpec] = []
    for index, frames in enumerate(FRAME_COUNTS):
        use_vfr = index % 3 == 2  # um terço dos segmentos vem do clipe de taxa variável
        specs.append(
            SceneSpec(
                clip_sha256=f"{index:064x}",
                clip_path=clip_vfr if use_vfr else clip_3s,
                in_s=0.0,
                motion="fit",
                frame_count=frames,
                fps=FPS,
                clip_duration_s=VFR_DURATION_S if use_vfr else 3.0,
            )
        )
    return specs


async def _render_all(specs: list[SceneSpec], profile: RenderProfile, folder: Path) -> list[Path]:
    await asyncio.to_thread(folder.mkdir, parents=True, exist_ok=True)
    paths: list[Path] = []
    for index, spec in enumerate(specs):
        out = folder / f"seg-{index:02d}.mp4"
        await render_segment(spec, profile, out)
        paths.append(out)
    return paths


async def _concat(paths: list[Path], folder: Path, output: Path) -> str:
    """Concatena com o demuxer e `-c copy`. Devolve o stderr (para checar avisos)."""
    listing = folder / "list.txt"
    await asyncio.to_thread(
        listing.write_text, "".join(f"file '{p.name}'\n" for p in paths), encoding="utf-8"
    )
    done = await run_checked(
        [
            "-hide_banner",
            "-y",
            "-loglevel",
            "warning",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(listing),
            "-c",
            "copy",
            str(output),
        ],
        timeout_s=300,
    )
    return done.stderr_tail


async def test_fifteen_segments_concatenate_to_exactly_790_frames(
    clip_video_3s: Path, clip_video_vfr: Path, tmp_path: Path
) -> None:
    assert sum(FRAME_COUNTS) == TOTAL
    folder = tmp_path / "segments"
    paths = await _render_all(
        _segment_specs(clip_video_3s, clip_video_vfr), RenderProfile(), folder
    )
    output = folder / "final.mp4"

    stderr = await _concat(paths, folder, output)

    assert await count_frames(output) == TOTAL
    probe = await ffprobe_json(output)
    assert abs(float(probe["format"]["duration"]) - TOTAL / FPS) <= 1 / FPS
    # "Non-monotonous DTS" e "non monotonically increasing dts": ambos contêm "monoton".
    assert "monoton" not in stderr.lower()


async def test_rerendering_one_segment_keeps_the_frames_identical(
    clip_video_3s: Path, clip_video_vfr: Path, tmp_path: Path
) -> None:
    folder = tmp_path / "segments"
    specs = _segment_specs(clip_video_3s, clip_video_vfr)
    profile = RenderProfile()
    paths = await _render_all(specs, profile, folder)
    first = folder / "final-first.mp4"
    await _concat(paths, folder, first)

    # mesmo hash: o segmento 6 é renderizado de novo (outro arquivo, mesmos insumos)
    again = folder / "seg-06-again.mp4"
    await render_segment(specs[6], profile, again)
    paths[6] = again
    second = folder / "final-second.mp4"
    await _concat(paths, folder, second)

    assert await count_frames(first) == await count_frames(second) == TOTAL
    first_md5 = await run_checked(
        ["-hide_banner", "-loglevel", "error", "-i", str(first), "-f", "framemd5", "-"],
        timeout_s=300,
    )
    second_md5 = await run_checked(
        ["-hide_banner", "-loglevel", "error", "-i", str(second), "-f", "framemd5", "-"],
        timeout_s=300,
    )
    assert first_md5.stdout == second_md5.stdout
