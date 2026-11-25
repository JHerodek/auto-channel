"""Áudio mestre derivado do documento da timeline (ADR-019): puro, sem I/O.

O editor muda duração e ordem dos clipes; a narração tem de seguir, senão o vídeo e o áudio
mestre deixam de ter a mesma duração (ADR-004). Cada clipe vira uma *peça* do mestre: o trecho
`[scene_offset, scene_offset + frame_count)` da narração da sua cena, em quadros. O que passa do
fim da narração vira silêncio, então a peça tem sempre exatamente `frame_count` quadros e o
invariante vídeo = áudio (±1 quadro) vale por construção.

`editor_mix` resume tudo o que o documento decide sobre o mestre (ajustes de mixagem, volumes e
peças). O job `audio.master` grava esse resumo em `audio_masters.mix_params["edit"]`; comparar os
dois diz se o mestre já segue o documento.
"""

import hashlib
import json
from typing import Any

from autochannel.domain.errors import DomainError
from autochannel.domain.timeline_doc import Doc
from autochannel.domain.timeline_ops import AUDIO_FIELDS

# Volume de trilha quando nem o mestre nem o projeto dizem outro (`video.music_volume`).
DEFAULT_MUSIC_VOLUME = 0.25

# Cena da narração base, na ordem do roteiro: `[scene_id, quadros]`.
BaseScenes = list[list[Any]]


def scene_offset(clip: dict[str, Any]) -> int:
    """Quadros do início da cena já consumidos por este clipe (aparo de início ou 2ª metade)."""
    return int(clip.get("scene_offset", 0))


def audio_pieces(doc: Doc) -> list[dict[str, Any]]:
    """Uma peça por clipe, na ordem da timeline."""
    return [
        {
            "clip_id": str(clip["id"]),
            "scene_id": str(clip["scene_id"]),
            "offset_frames": scene_offset(clip),
            "frame_count": int(clip["frame_count"]),
            "volume": float(clip.get("volume", 1.0)),
        }
        for clip in doc.get("clips", [])
    ]


def _is_identity(pieces: list[dict[str, Any]], base: BaseScenes) -> bool:
    """As peças são a narração base inteira, na ordem original: o mestre base serve."""
    if len(pieces) != len(base):
        return False
    return all(
        piece["scene_id"] == str(scene_id)
        and piece["offset_frames"] == 0
        and piece["frame_count"] == int(frames)
        for piece, (scene_id, frames) in zip(pieces, base, strict=True)
    )


def editor_mix(doc: Doc, base: BaseScenes) -> dict[str, Any]:
    """Resumo canônico do que o documento pede ao áudio mestre.

    `pieces` é `None` quando o documento não mudou duração nem ordem (o mestre segue a narração
    base); aí o volume por clipe vai por cena, como antes. Senão, cada peça leva o seu volume.
    """
    tuning = {key: value for key, value in (doc.get("audio") or {}).items() if key in AUDIO_FIELDS}
    pieces = audio_pieces(doc)
    if _is_identity(pieces, base):
        return {
            "tuning": tuning,
            "scene_volumes": {
                piece["scene_id"]: piece["volume"] for piece in pieces if piece["volume"] != 1.0
            },
            "pieces": None,
        }
    return {
        "tuning": tuning,
        "scene_volumes": {},
        "pieces": [
            {key: piece[key] for key in ("scene_id", "offset_frames", "frame_count", "volume")}
            for piece in pieces
        ],
    }


def neutral_mix(music_volume: float = DEFAULT_MUSIC_VOLUME) -> dict[str, Any]:
    """O que um mestre feito sem rascunho equivale para o editor (documento recém-aberto, que
    nasce com o volume de trilha que o mestre aplica)."""
    return {"tuning": {"music_volume": music_volume}, "scene_volumes": {}, "pieces": None}


def mix_digest(mix: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(mix, sort_keys=True).encode("utf-8")).hexdigest()


def check_audio_plan(doc: Doc, base: BaseScenes) -> None:
    """Confere se o mestre consegue seguir o documento; erro de regra vira 422.

    Toda peça precisa de uma cena da narração atual (senão não há o que cortar) e começar dentro
    dela ou logo no fim. A soma das peças é, por construção, o total de quadros da timeline.
    """
    frames_by_scene = {str(scene_id): int(frames) for scene_id, frames in base}
    errors: list[dict[str, str]] = []
    for piece in audio_pieces(doc):
        frames = frames_by_scene.get(piece["scene_id"])
        if frames is None:
            errors.append(
                {"field": f"clips[{piece['clip_id']}]", "message": "cena sem narração atual"}
            )
            continue
        if not 0 <= piece["offset_frames"] <= frames:
            errors.append(
                {
                    "field": f"clips[{piece['clip_id']}].scene_offset",
                    "message": "começa fora da narração da cena",
                }
            )
    if errors:
        raise DomainError(
            code="timeline.audio_unplannable",
            title="O áudio mestre não acompanha esta edição",
            status=422,
            errors=errors,
        )


def piece_sample_ranges(
    pieces: list[dict[str, Any]], fps: int, sample_rate: int
) -> list[tuple[int, int]]:
    """Para cada peça: (amostra inicial na narração da cena, amostras da peça).

    O tamanho segue a grade cumulativa do mestre (`round(quadro x sr / fps)`), então a soma das
    peças é exatamente `quadros totais x sr / fps` e as fronteiras caem nos quadros da timeline.
    O chamador copia a narração a partir do início e completa com silêncio o que faltar.
    """

    def samples(frames: int) -> int:  # arredonda meio para cima, em inteiros (sem float)
        return (2 * frames * sample_rate + fps) // (2 * fps)

    out: list[tuple[int, int]] = []
    cursor = 0
    for piece in pieces:
        start = cursor
        cursor += int(piece["frame_count"])
        out.append((samples(int(piece["offset_frames"])), samples(cursor) - samples(start)))
    return out
