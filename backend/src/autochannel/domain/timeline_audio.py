"""Áudio mestre derivado do documento da timeline (ADR-019): puro, sem I/O.

O editor muda duração e ordem dos clipes; a narração tem de seguir, senão o vídeo e o áudio
mestre deixam de ter a mesma duração (ADR-004). Cada clipe vira uma *peça* do mestre: o trecho
`[scene_offset, scene_offset + frame_count)` da narração da sua cena, em quadros. O que passa do
fim da narração vira silêncio, então a peça tem sempre exatamente `frame_count` quadros e o
invariante vídeo = áudio (±1 quadro) vale por construção.

Transição de vídeo entre dois clipes (xfade) vira *crossfade* de áudio com a mesma duração,
centrado na fronteira como a junção do vídeo (`render.junctions`): a peça de saída continua `d/2`
quadros além do seu fim (narração da cena ou silêncio) e a de entrada começa `d/2` antes (idem),
e as duas se sobrepõem em `d` quadros. A soma das peças não muda: o mestre continua com os quadros
da timeline. Corte sem transição continua seco.

`editor_mix` resume tudo o que o documento decide sobre o mestre (ajustes de mixagem, volumes,
peças e crossfades). O job `audio.master` grava esse resumo em
`audio_masters.mix_params["edit"]`; comparar os dois diz se o mestre já segue o documento.
"""

import hashlib
import json
from dataclasses import dataclass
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


def audio_crossfades(doc: Doc) -> list[int]:
    """Quadros de crossfade em cada junção (entre o clipe `i` e o `i + 1`); 0 é corte seco.

    A duração é a da transição de vídeo do documento (sempre par, F3-T13)."""
    clips = doc.get("clips", [])
    by_pair = {
        (str(item["from_clip"]), str(item["to_clip"])): int(item["frame_count"])
        for item in doc.get("transitions", [])
    }
    return [
        by_pair.get((str(clips[index]["id"]), str(clips[index + 1]["id"])), 0)
        for index in range(len(clips) - 1)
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
    Com transição, o mestre é sempre por peças e `crossfades` traz os quadros de cada junção; sem
    transição a chave não aparece (o resumo é o mesmo de antes e nada é remixado à toa).
    """
    tuning = {key: value for key, value in (doc.get("audio") or {}).items() if key in AUDIO_FIELDS}
    pieces = audio_pieces(doc)
    crossfades = audio_crossfades(doc)
    if not any(crossfades) and _is_identity(pieces, base):
        return {
            "tuning": tuning,
            "scene_volumes": {
                piece["scene_id"]: piece["volume"] for piece in pieces if piece["volume"] != 1.0
            },
            "pieces": None,
        }
    mix: dict[str, Any] = {
        "tuning": tuning,
        "scene_volumes": {},
        "pieces": [
            {key: piece[key] for key in ("scene_id", "offset_frames", "frame_count", "volume")}
            for piece in pieces
        ],
    }
    if any(crossfades):
        mix["crossfades"] = crossfades
    return mix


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


@dataclass(frozen=True)
class PieceCut:
    """Corte de uma peça na narração da sua cena, com as sobras dos crossfades.

    `source_start` pode ser negativo (o crossfade de entrada começa antes da narração: silêncio).
    O arquivo da peça tem `samples` amostras: `head` de entrada, a peça e `tail` de saída.
    """

    source_start: int
    samples: int
    head: int
    tail: int

    @property
    def nominal(self) -> int:
        """Amostras que a peça ocupa no mestre (sem as sobras)."""
        return self.samples - self.head - self.tail


def piece_cuts(
    pieces: list[dict[str, Any]], crossfades: list[int], fps: int, sample_rate: int
) -> list[PieceCut]:
    """Plano das peças com crossfade centrado em cada junção com transição.

    Na junção no quadro `F` com transição de `d` quadros, a janela é `[F - d/2, F + d/2)` da grade
    cumulativa: a peça de saída ganha `tail = S(F + d/2) - S(F)` amostras além do fim e a de
    entrada `head = S(F) - S(F - d/2)` antes do início. A sobreposição na junção é `tail + head`,
    então `soma(samples) - soma(sobreposições) = soma(nominal)`: o total do mestre não muda.
    """
    if len(crossfades) != max(len(pieces) - 1, 0):
        raise ValueError("um crossfade por junção")

    def samples(frames: int) -> int:  # a mesma grade de `piece_sample_ranges`
        return (2 * frames * sample_rate + fps) // (2 * fps)

    ranges = piece_sample_ranges(pieces, fps, sample_rate)
    heads = [0] * len(pieces)
    tails = [0] * len(pieces)
    boundary = 0
    for index, piece in enumerate(pieces[:-1]):
        boundary += int(piece["frame_count"])
        half = crossfades[index] // 2
        if half:
            tails[index] = samples(boundary + half) - samples(boundary)
            heads[index + 1] = samples(boundary) - samples(boundary - half)
    return [
        PieceCut(
            source_start=offset - head,
            samples=head + total + tail,
            head=head,
            tail=tail,
        )
        for (offset, total), head, tail in zip(ranges, heads, tails, strict=True)
    ]
