"""Recorte da timeline para o "Renderizar trecho" (F3-T21, passo 1): puro, sem I/O.

Mantém os clipes que tocam o intervalo, apara os das bordas (pelo `in_frame`) e reposiciona
tudo a partir do quadro 0. Textos que tocam o intervalo são recortados e deslocados.

Uma transição que cruza a borda do trecho não pode ser cortada no meio (o xfade precisa dos
dois lados). Por isso o recorte é alargado para cobrir a junção inteira (`widen_for_transitions`),
e o vídeo montado é cortado de volta com precisão de quadro (`Timeline.video_cut`). O áudio
continua cortado exatamente no intervalo pedido.
"""

from typing import Any

from autochannel.domain.errors import DomainError
from autochannel.domain.timeline_doc import Doc, clone, reflow

MAX_RANGE_S = 10


def _check_bounds(doc: Doc, start_frame: int, end_frame: int) -> None:
    total = sum(int(clip["frame_count"]) for clip in doc["clips"])
    if not 0 <= start_frame < end_frame <= total:
        raise DomainError(
            code="range.out_of_timeline",
            title="Trecho fora da timeline",
            status=422,
            detail=f"O intervalo deve ficar entre 0 e {total} quadros.",
        )


def widen_for_transitions(doc: Doc, start_frame: int, end_frame: int) -> tuple[int, int]:
    """Intervalo que cobre toda junção tocada pelo trecho.

    A junção de `d` quadros centrada na fronteira precisa de peças de pelo menos `2d` de cada
    lado (regra do planejador de junções: `d <= menor clipe // 2`). Por isso a margem é `2d` para
    cada lado da fronteira, limitada ao início e ao fim da timeline. Repete até estabilizar.
    """
    starts = {str(clip["id"]): int(clip["start_frame"]) for clip in doc["clips"]}
    total = sum(int(clip["frame_count"]) for clip in doc["clips"])
    spans: list[tuple[int, int]] = []
    for item in doc.get("transitions", []):
        boundary = starts.get(str(item["to_clip"]))
        if boundary is None:
            continue
        frames = int(item["frame_count"])
        margin = 2 * (frames + frames % 2)  # o planejador de junções arredonda para par (F3-T13)
        spans.append((boundary - margin, boundary + margin))
    left, right = start_frame, end_frame
    changed = True
    while changed:
        changed = False
        for span_start, span_end in spans:
            touches = span_start < right and left < span_end
            if touches and (span_start < left or span_end > right):
                left, right = min(left, span_start), max(right, span_end)
                changed = True
    return max(0, left), min(total, right)


def slice_timeline(doc: Doc, start_frame: int, end_frame: int) -> Doc:
    """Documento do trecho `[start_frame, end_frame)`, com quadros a partir de 0."""
    fps = int(doc["fps"])
    _check_bounds(doc, start_frame, end_frame)
    if end_frame - start_frame > MAX_RANGE_S * fps:
        raise DomainError(
            code="range.too_long",
            title="Trecho longo demais",
            status=422,
            detail=f"A prévia de trecho aceita até {MAX_RANGE_S} segundos.",
        )
    out = cut_span(doc, start_frame, end_frame)
    out["audio"] = {
        **doc.get("audio", {}),
        "cut_start_s": start_frame / fps,
        "cut_duration_s": (end_frame - start_frame) / fps,
    }
    return out


def cut_span(doc: Doc, start_frame: int, end_frame: int) -> Doc:
    """Recorte de `[start_frame, end_frame)` sem o limite de duração (usado com o alargamento)."""
    _check_bounds(doc, start_frame, end_frame)
    out = clone(doc)
    clips: list[dict[str, Any]] = []
    position = 0
    for clip in doc["clips"]:
        clip_start = int(clip["start_frame"])
        clip_end = clip_start + int(clip["frame_count"])
        left, right = max(start_frame, clip_start), min(end_frame, clip_end)
        if left >= right:
            continue
        piece = dict(clip)
        # `in_frame` é o ponto na fonte (também no loop). A posição do trecho dentro da cena é
        # outra coisa: legendas e zoom usam `scene_offset`, e só o trecho a preenche (F3-T21)
        piece["scene_offset"] = int(clip.get("scene_offset", 0)) + (left - clip_start)
        piece["zoom_frames"] = int(
            clip.get("zoom_frames") or clip.get("scene_frames") or clip["frame_count"]
        )
        piece["in_frame"] = int(clip["in_frame"]) + (left - clip_start)
        piece["frame_count"] = right - left
        clips.append(piece)
        position += right - left
    out["clips"] = clips

    out["texts"] = []
    for text in doc.get("texts", []):
        left = max(start_frame, int(text["start_frame"]))
        right = min(end_frame, int(text["start_frame"]) + int(text["frame_count"]))
        if left < right:
            out["texts"].append(
                {**text, "start_frame": left - start_frame, "frame_count": right - left}
            )

    kept = {str(clip["id"]) for clip in clips}
    out["transitions"] = [
        item
        for item in doc.get("transitions", [])
        if str(item["from_clip"]) in kept and str(item["to_clip"]) in kept
    ]
    # Sem `validate_doc`: a regra "transição até metade do clipe menor" é do editor. Um trecho
    # que cobre a junção tem d/2 quadros de cada lado, e isso basta para o render (F3-T21).
    reflow(out)
    return out
