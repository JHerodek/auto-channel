"""Reenquadramento 9:16 (F3-T01): grafo puro de FFmpeg para o Short vertical.

Dois modos (`video.vertical_mode`): `blur_bg`, fundo do mesmo clipe esticado e borrado com o
clipe encaixado na frente (padrão), e `crop_center`, corte central. Os dois terminam em `[vout]`.
"""

from autochannel.render.profile import RenderProfile

VERTICAL_MODES = ("blur_bg", "crop_center")
BLUR_SIGMA = 20  # `boxblur` do fundo: raio 20, 2 passes
BLUR_PASSES = 2


def vertical_graph(mode: str, profile: RenderProfile) -> str:
    """Grafo `-filter_complex` com entrada `[0:v]` e saída `[vout]` no tamanho do perfil."""
    width, height, fps = profile.width, profile.height, profile.fps
    if mode == "blur_bg":
        return (
            "[0:v]split=2[bg][fg];"
            f"[bg]scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},boxblur={BLUR_SIGMA}:{BLUR_PASSES}[bgb];"
            f"[fg]scale={width}:-2[fgs];"
            f"[bgb][fgs]overlay=(W-w)/2:(H-h)/2,fps={fps},setsar=1,"
            f"{profile.color_filters()}[vout]"
        )
    if mode == "crop_center":
        return (
            f"[0:v]scale=-2:{height},crop={width}:{height},fps={fps},setsar=1,"
            f"{profile.color_filters()}[vout]"
        )
    raise ValueError(f"modo vertical desconhecido: {mode}")
