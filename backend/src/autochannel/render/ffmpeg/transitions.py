"""Comando do segmento de junção com `xfade` (F3-T13, passo 2): função pura.

A entrada são dois trechos já normalizados com exatamente `d` quadros cada (a cauda de A e a
cabeça de B). A saída tem `d` quadros e passa pela mesma normalização rígida das cenas (ADR-004).
"""

from autochannel.render.profile import RenderProfile

TRANSITION_KINDS = ("fade", "fadeblack", "wipeleft", "slideleft", "dissolve")


def build_junction_args(
    a_tail: str, b_head: str, output: str, kind: str, d: int, profile: RenderProfile
) -> list[str]:
    if kind not in TRANSITION_KINDS:
        raise ValueError(f"transição sem suporte no FFmpeg fixado: {kind}")
    duration = f"{d / profile.fps:.6f}"
    graph = f"[0:v][1:v]xfade=transition={kind}:duration={duration}:offset=0,format=yuv420p[vout]"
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
