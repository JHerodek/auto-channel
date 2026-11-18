"""Compilador de segmento só de vídeo (ADR-004): quadros exatos e normalização rígida.

`build_segment_args` é função pura: devolve a lista de argumentos do ffmpeg (sem executar nada),
testável por golden. `-frames:v` é o que garante o número exato de quadros; `-t` não basta.
`render_segment` executa e confere a contagem real com o ffprobe.
"""

import json
from pathlib import Path

from autochannel.render.errors import RenderError
from autochannel.render.ffmpeg.binaries import ffmpeg_path, ffprobe_path
from autochannel.render.ffmpeg.run import run_checked
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec

SEGMENT_TIMEOUT_S = 600
PROBE_TIMEOUT_S = 60
KEN_BURNS_ZOOM_END = 1.12
KEN_BURNS_PRESCALE_WIDTH = 2560
_QUIET = ["-y", "-hide_banner", "-loglevel", "error"]


def escape_filter_path(path: str) -> str:
    """Caminho dentro de um filtro: barras para frente e dois-pontos escapados."""
    return path.replace("\\", "/").replace(":", "\\:")


def _seconds(value: float) -> str:
    return f"{value:g}"


def build_segment_args(
    scene: SceneSpec,
    profile: RenderProfile,
    output: str,
    ass: str | None = None,
    fonts_dir: str | None = None,
) -> list[str]:
    width, height, fps = profile.width, profile.height, profile.fps
    count = scene.frame_count
    args = list(_QUIET)
    if scene.motion == "ken_burns":
        args += ["-loop", "1", "-i", str(scene.clip_path)]
        zoom = (
            f"z='min(1.0+{KEN_BURNS_ZOOM_END - 1:g}*on/{count},{KEN_BURNS_ZOOM_END:g})':"
            "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d=1:s={width}x{height}:fps={fps}"
        )
        filters = [f"scale={KEN_BURNS_PRESCALE_WIDTH}:-2", f"zoompan={zoom}", "format=yuv420p"]
    else:
        if scene.in_s > 0:
            args += ["-ss", _seconds(scene.in_s)]
        if scene.loop:
            args += ["-stream_loop", "-1"]
        args += ["-i", str(scene.clip_path)]
        filters = [
            f"scale={width}:{height}:force_original_aspect_ratio=increase",
            f"crop={width}:{height}",
            f"fps={fps}",
            "setsar=1",
            "format=yuv420p",
        ]
    if ass is not None:
        ass_filter = f"ass={escape_filter_path(ass)}"
        if fonts_dir is not None:
            ass_filter += f":fontsdir={escape_filter_path(fonts_dir)}"
        filters.append(ass_filter)
    args += ["-vf", ",".join(filters), "-frames:v", str(count)]
    args += profile.normalization_args()
    args.append(output)
    return args


async def count_frames(path: Path) -> int:
    done = await run_checked(
        [
            "-v",
            "error",
            "-count_frames",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=nb_read_frames",
            "-of",
            "json",
            str(path),
        ],
        timeout_s=PROBE_TIMEOUT_S,
        binary=ffprobe_path(),
    )
    data = json.loads(done.stdout.decode("utf-8"))
    streams = data.get("streams") or []
    if not streams:
        raise RenderError(f"{path.name} não tem fluxo de vídeo", code="render.no_video")
    return int(streams[0]["nb_read_frames"])


async def render_segment(
    scene: SceneSpec,
    profile: RenderProfile,
    output: Path,
    ass: Path | None = None,
    fonts_dir: Path | None = None,
) -> None:
    """Renderiza a cena e confere que o arquivo tem exatamente `frame_count` quadros."""
    args = build_segment_args(
        scene,
        profile,
        str(output),
        str(ass) if ass is not None else None,
        str(fonts_dir) if fonts_dir is not None else None,
    )
    await run_checked(args, timeout_s=SEGMENT_TIMEOUT_S, binary=ffmpeg_path())
    frames = await count_frames(output)
    if frames != scene.frame_count:
        raise RenderError(
            f"segmento com {frames} quadros, esperado {scene.frame_count}",
            code="render.frame_mismatch",
        )
