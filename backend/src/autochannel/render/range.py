"""Recorte da timeline para o "Renderizar trecho" (F3-T21, passo 1): puro, sem I/O.

Mantém os clipes que tocam o intervalo, apara os das bordas (pelo `in_frame`) e reposiciona
tudo a partir do quadro 0. Textos que tocam o intervalo são recortados e deslocados. A
transição só sobrevive se os dois clipes continuam vizinhos e a duração ainda cabe.
"""

from typing import Any

from autochannel.domain.errors import DomainError
from autochannel.domain.timeline_doc import Doc, clone, reflow, validate_doc

MAX_RANGE_S = 10


def slice_timeline(doc: Doc, start_frame: int, end_frame: int) -> Doc:
    """Documento do trecho `[start_frame, end_frame)`, com quadros a partir de 0."""
    fps = int(doc["fps"])
    total = sum(int(clip["frame_count"]) for clip in doc["clips"])
    if not 0 <= start_frame < end_frame <= total:
        raise DomainError(
            code="range.out_of_timeline",
            title="Trecho fora da timeline",
            status=422,
            detail=f"O intervalo deve ficar entre 0 e {total} quadros.",
        )
    if end_frame - start_frame > MAX_RANGE_S * fps:
        raise DomainError(
            code="range.too_long",
            title="Trecho longo demais",
            status=422,
            detail=f"A prévia de trecho aceita até {MAX_RANGE_S} segundos.",
        )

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
    out["audio"] = {
        **doc.get("audio", {}),
        "cut_start_s": start_frame / fps,
        "cut_duration_s": (end_frame - start_frame) / fps,
    }
    reflow(out)
    validate_doc(out)
    return out
