"""Hash do segmento (ADR-004): só os insumos que mudam o quadro. Posição e índice ficam de fora.

Assim, mover, aparar ou inserir cenas antes não invalida o cache: o mesmo segmento serve de novo.
"""

import hashlib
import json
from dataclasses import asdict
from typing import Any

from autochannel.render.captions import CAPTION_STYLE, CAPTION_STYLE_VERSION, CaptionStyle
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec

# Versão da receita do Ken Burns (zoom, pré-escala, corte). Mudou o filtro, muda aqui: o cache
# antigo de imagens não pode ser servido. 2 = pré-escala cortada na proporção do vídeo.
KEN_BURNS_RECIPE_VERSION = 2

# Versão da receita dos textos sobrepostos (estilos, fade e escape do ASS). Mudou, sobe aqui.
OVERLAY_RECIPE_VERSION = 2

# Versão da receita da junção (F3-T13): sobras com tpad + xfade. Mudou a receita, sobe aqui.
JUNCTION_RECIPE_VERSION = 1


def sha256_json(data: Any) -> str:
    payload = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def segment_hash(
    scene: SceneSpec,
    profile: RenderProfile,
    caption_style: CaptionStyle = CAPTION_STYLE,
    vertical_mode: str | None = None,
) -> str:
    # As versões só entram quando se aplicam: segmentos sem legenda/imagem mantêm o hash.
    extra: dict[str, Any] = (
        {"caption_style": {"version": CAPTION_STYLE_VERSION, "style": asdict(caption_style)}}
        if scene.captions
        else {}
    )
    if scene.motion == "ken_burns":
        extra["ken_burns_recipe"] = KEN_BURNS_RECIPE_VERSION
        # o zoom só entra no hash quando um trecho o desloca (F3-T21): cenas inteiras mantêm o hash
        if scene.zoom_head or (scene.zoom_total not in (None, scene.frame_count)):
            extra["ken_burns_zoom"] = [scene.zoom_head, scene.zoom_total or scene.frame_count]
    if scene.loop and scene.in_s > 0 and vertical_mode is None:  # trim após o laço (F3-T21)
        extra["loop_entry"] = 1
    if vertical_mode is not None:  # só o 9:16 (F3-T01); o 16:9 mantém o hash
        extra["vertical_mode"] = vertical_mode
    if scene.overlays:  # textos sobrepostos entram só quando existem (F3-T12)
        extra["overlays"] = {
            # 2 = BorderStyle no Format (faixa do lower_third), fade só nas bordas reais do texto
            # e escape de controles/barra invertida: o cache da versão 1 é refeito uma vez
            "version": OVERLAY_RECIPE_VERSION,
            "items": [
                [o.start_s, o.end_s, o.text, o.preset, o.fade_in, o.fade_out]
                for o in scene.overlays
            ],
        }
    return sha256_json(
        {
            **extra,
            "clip_asset_sha": scene.clip_sha256,
            "in_s": scene.in_s,
            "motion": scene.motion,
            "captions": [[c.start_s, c.end_s, c.text] for c in scene.captions],
            "frame_count": scene.frame_count,
            "transition_in": scene.transition_in.model_dump(mode="json")
            if scene.transition_in
            else None,
            "transition_out": scene.transition_out.model_dump(mode="json")
            if scene.transition_out
            else None,
            "profile": profile.hash(),
        }
    )


def junction_hash(
    a_clip_sha256: str,
    a_tail_from_s: float,
    b_clip_sha256: str,
    b_head_from_s: float,
    d: int,
    kind: str,
    profile: RenderProfile,
) -> str:
    """Hash do segmento de junção J(A,B) (F3-T13, passo 3).

    Só o que entra nos quadros de J: o clipe de cada lado e o ponto da fonte onde o trecho
    começa (que já resume in/out e duração da cena), a duração `d`, o tipo de transição e o
    perfil (resolução, fps, cor, encoder). Legendas, textos sobrepostos e o movimento da cena não
    são queimados em J e ficam de fora: mexer só na legenda de A invalida A, não as junções. A
    posição na timeline também não entra (ADR-004).
    """
    return sha256_json(
        {
            "kind": "junction",
            "from": {"clip_asset_sha": a_clip_sha256, "from_s": round(a_tail_from_s, 6)},
            "to": {"clip_asset_sha": b_clip_sha256, "from_s": round(b_head_from_s, 6)},
            "d": d,
            "transition": kind,
            "profile": profile.hash(),
            # Versão da receita (sobras + xfade). Mudou a receita, muda aqui: o cache antigo sai.
            "junction_recipe": JUNCTION_RECIPE_VERSION,
        }
    )
