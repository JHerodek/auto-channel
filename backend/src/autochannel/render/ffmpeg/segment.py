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
from autochannel.render.reframe import vertical_graph
from autochannel.render.scene_spec import SceneSpec

SEGMENT_TIMEOUT_S = 600
PROBE_TIMEOUT_S = 60
KEN_BURNS_ZOOM_END = 1.12
KEN_BURNS_PRESCALE_WIDTH = 2560
_QUIET = ["-y", "-hide_banner", "-loglevel", "error"]


def escape_filter_path(path: str) -> str:
    """Caminho dentro de um filtro `-vf`, com os dois níveis de escape do FFmpeg.

    Barras invertidas viram `/` (caminhos do Windows). Nível 1 (opção do filtro): `'`, `:` e `=`.
    Nível 2 (grafo): `\\`, `'`, `[`, `]`, `,` e `;`. Assim `:` vira `\\:` e `'` vira `\\\'`.
    """
    level1 = path.replace("\\", "/")
    for char in ("'", ":", "="):
        level1 = level1.replace(char, "\\" + char)
    return "".join("\\" + c if c in "\\'[],;" else c for c in level1)


def _seconds(value: float) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".") or "0"


def _ass_filter(ass: str, fonts_dir: str | None) -> str:
    ass_filter = f"ass={escape_filter_path(ass)}"
    if fonts_dir is not None:
        ass_filter += f":fontsdir={escape_filter_path(fonts_dir)}"
    return ass_filter


def build_segment_args(
    scene: SceneSpec,
    profile: RenderProfile,
    output: str,
    ass: str | None = None,
    fonts_dir: str | None = None,
    vertical_mode: str | None = None,
) -> list[str]:
    width, height, fps = profile.width, profile.height, profile.fps
    count = scene.frame_count
    args = list(_QUIET)
    if vertical_mode is not None and scene.motion == "fit":
        # Reenquadramento vertical (F3-T01): grafo próprio com `[vout]`, sem `-vf`.
        if scene.in_s > 0:
            args += ["-ss", _seconds(scene.in_s)]
        if scene.loop:
            args += ["-stream_loop", "-1"]
        args += ["-i", str(scene.clip_path)]
        graph = vertical_graph(vertical_mode, profile)
        out_label = "vout"
        if ass is not None:
            graph += f";[vout]{_ass_filter(ass, fonts_dir)}[vsub]"
            out_label = "vsub"
        args += ["-filter_complex", graph, "-map", f"[{out_label}]", "-frames:v", str(count)]
        args += profile.normalization_args()
        args.append(output)
        return args
    if scene.motion == "ken_burns":
        args += ["-loop", "1", "-i", str(scene.clip_path)]
        head = scene.zoom_head
        total = scene.zoom_total or (head + count if head else count)
        progress = "on" if head == 0 else f"(on+{head})"
        zoom = (
            f"z='min(1.0+{KEN_BURNS_ZOOM_END - 1:g}*{progress}/{total},{KEN_BURNS_ZOOM_END:g})':"
            "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d=1:s={width}x{height}:fps={fps}"
        )
        # Pré-escala já no formato do vídeo (corta o excesso): o zoompan não preserva a proporção.
        pre_w = KEN_BURNS_PRESCALE_WIDTH
        pre_h = round(pre_w * height / width / 2) * 2
        filters = [
            f"scale={pre_w}:{pre_h}:force_original_aspect_ratio=increase",
            f"crop={pre_w}:{pre_h}",
            f"zoompan={zoom}",
            profile.color_filters(),
        ]
    else:
        loop_head: list[str] = []
        if scene.loop:
            # Em loop, o trim vem DEPOIS do laço: com -ss antes do -i, cada volta voltaria ao
            # ponto de entrada, e o render final volta ao início do arquivo (F3-T21).
            args += ["-stream_loop", "-1", "-i", str(scene.clip_path)]
            if scene.in_s > 0:
                loop_head = [f"trim=start_frame={round(scene.in_s * fps)}", "setpts=PTS-STARTPTS"]
        else:
            if scene.in_s > 0:
                args += ["-ss", _seconds(scene.in_s)]
            args += ["-i", str(scene.clip_path)]
        filters = [
            f"scale={width}:{height}:force_original_aspect_ratio=increase",
            f"crop={width}:{height}",
            f"fps={fps}",
            "setsar=1",
            profile.color_filters(),
            # o trim fica depois do fps: o trecho pega os mesmos quadros do render final (F3-T21)
            *loop_head,
        ]
    if ass is not None:
        filters.append(_ass_filter(ass, fonts_dir))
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
    vertical_mode: str | None = None,
) -> None:
    """Renderiza a cena e confere que o arquivo tem exatamente `frame_count` quadros."""
    args = build_segment_args(
        scene,
        profile,
        str(output),
        str(ass) if ass is not None else None,
        str(fonts_dir) if fonts_dir is not None else None,
        vertical_mode=vertical_mode,
    )
    await run_checked(args, timeout_s=SEGMENT_TIMEOUT_S, binary=ffmpeg_path())
    frames = await count_frames(output)
    if frames != scene.frame_count:
        raise RenderError(
            f"segmento com {frames} quadros, esperado {scene.frame_count}",
            code="render.frame_mismatch",
        )
