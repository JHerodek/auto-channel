"""Comando do segmento de junção com `xfade` (F3-T13, passo 2): função pura.

A entrada são dois trechos já normalizados com exatamente `d` quadros cada (a cauda de A e a
cabeça de B). A saída tem `d` quadros e passa pela mesma normalização rígida das cenas (ADR-004).
"""

import math
import re
from collections.abc import Awaitable, Callable

from autochannel.render.ffmpeg.run import Completed, run_checked
from autochannel.render.profile import RenderProfile

# Presets do editor (F3-T13), na ordem do seletor. Só os que o FFmpeg fixado tem são oferecidos.
TRANSITION_KINDS = ("fade", "fadeblack", "wipeleft", "slideleft", "dissolve")

Runner = Callable[..., Awaitable[Completed]]
# Linha de valor do enum `transition` em `ffmpeg -h filter=xfade`: "     fade   0   ..FV... ..."
_XFADE_VALUE = re.compile(r"^\s+([a-z][a-z0-9_]*)\s+-?\d+\s+\S*FV\S*", re.MULTILINE)
_supported_cache: dict[str, tuple[str, ...]] = {}


def parse_xfade_transitions(help_text: str) -> set[str]:
    """Nomes das transições que o `xfade` deste FFmpeg conhece (saída de `-h filter=xfade`)."""
    start = help_text.find("transition")
    if start < 0:
        return set()
    return {match.group(1) for match in _XFADE_VALUE.finditer(help_text, start)}


async def supported_transitions(*, runner: Runner = run_checked) -> tuple[str, ...]:
    """Presets do editor que o FFmpeg do `ffmpeg.lock` suporta (lido uma vez por processo)."""
    key = "xfade"
    if key not in _supported_cache:
        done = await runner(["-hide_banner", "-h", "filter=xfade"], timeout_s=10)
        known = parse_xfade_transitions(done.stdout.decode("utf-8", "replace"))
        _supported_cache[key] = tuple(kind for kind in TRANSITION_KINDS if kind in known)
    return _supported_cache[key]


def clear_supported_cache() -> None:
    _supported_cache.clear()


def build_junction_args(
    a_tail: str, b_head: str, output: str, kind: str, d: int, profile: RenderProfile
) -> list[str]:
    if kind not in TRANSITION_KINDS:
        raise ValueError(f"transição sem suporte no FFmpeg fixado: {kind}")
    # `(d-1)/fps` fecha a transição em 100% B e mantém d quadros (medido com o FFmpeg fixado).
    duration = f"{(d - 1) / profile.fps:.6f}"
    graph = f"[0:v][1:v]xfade=transition={kind}:duration={duration}:offset=0,"
    graph += f"{profile.color_filters()}[vout]"
    return [
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        a_tail,
        "-i",
        b_head,
        "-filter_complex",
        graph,
        "-map",
        "[vout]",
        "-frames:v",
        str(d),
        *profile.normalization_args(),
        output,
    ]


def build_handle_args(
    clip: str,
    from_s: float,
    count: int,
    profile: RenderProfile,
    output: str,
    *,
    is_image: bool,
    loop: bool = False,
) -> list[str]:
    """Trecho de `count` quadros do clipe a partir de `from_s` (segundos), já normalizado.

    Se o trecho começa antes do clipe (`from_s` < 0), repete o primeiro quadro; se passa do
    fim, repete o último. Assim a junção sempre tem exatamente `count` quadros, sem desvio.
    """
    width, height, fps = profile.width, profile.height, profile.fps
    base = ["-hide_banner", "-loglevel", "error", "-y"]
    scale = [
        f"scale={width}:{height}:force_original_aspect_ratio=increase",
        f"crop={width}:{height}",
    ]
    if is_image:
        args = [*base, "-loop", "1", "-i", clip]
        filters = [*scale, f"fps={fps}", "setsar=1", profile.color_filters()]
    else:
        # Tolerância de ponto flutuante: 4,0000000001 quadros é 4, não 5.
        lead = max(0, math.ceil(-from_s * fps - 1e-6))  # quadros repetidos antes da fonte
        seek = max(0.0, from_s)
        args = [*base]
        # Em loop, o trim vem depois do laço (com -ss antes, cada volta voltaria ao ponto de
        # entrada e a cauda sairia de outro quadro que o final; F3-T21).
        loop_trim: list[str] = []
        if loop:  # clipe mais curto que a cena: repete o vídeo, como o segmento de cena
            args += ["-stream_loop", "-1"]
            if seek > 0:
                loop_trim = [f"trim=start_frame={round(seek * fps)}", "setpts=PTS-STARTPTS"]
        elif seek > 0:
            args += ["-ss", f"{seek:.6f}"]
        args += ["-i", clip]
        filters = [
            *scale,
            f"fps={fps}",
            "setsar=1",
            profile.color_filters(),
            *loop_trim,
            f"tpad=start_mode=clone:start={lead}:stop_mode=clone:stop={count}",
        ]
    return [
        *args,
        "-vf",
        ",".join(filters),
        "-frames:v",
        str(count),
        *profile.normalization_args(),
        output,
    ]
