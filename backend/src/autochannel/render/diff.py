"""Planejamento do re-render incremental (F3-T02): quais segmentos já existem em cache.

O `segment_hash` de uma cena não depende da posição dela na timeline (ADR-004): mover uma
cena não muda o hash; editar a legenda ou aparar o clipe muda só a cena afetada. Estas funções
são puras: quem consulta o banco (hashes conhecidos) é o chamador.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from uuid import UUID

from autochannel.render.captions import CAPTION_STYLE, CaptionStyle
from autochannel.render.hashing import junction_hash, segment_hash
from autochannel.render.junctions import ScenePiece, build_montage
from autochannel.render.overlays import OverlayCue, localize
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec
from autochannel.render.timeline import SceneEntry, Timeline


@dataclass(frozen=True)
class SegmentPlan:
    scene_id: UUID
    kind: Literal["scene", "junction"]
    segment_hash: str
    cached: bool  # já existe asset com esse hash (em qualquer render do projeto)
    to_scene_id: UUID | None = None  # só nas junções: a cena que entra (scene_id é a que sai)


def scene_digest(
    entry: SceneEntry,
    profile: RenderProfile,
    clip_sha256: str,
    *,
    caption_style: CaptionStyle = CAPTION_STYLE,
    vertical_mode: str | None = None,
    clip_duration_s: float = 0.0,
    overlays: tuple[OverlayCue, ...] = (),
) -> str:
    """Mesmo cálculo do job `render.segment`, sem tocar no disco (o caminho do clipe não entra).

    Para uma cena, passe a duração real do clipe e os textos localizados, como o job faz; as
    junções usam o padrão (sem textos), igual ao job `render.junction`.
    """
    spec = SceneSpec.from_entry(
        entry,
        clip_sha256=clip_sha256,
        clip_path=Path(),
        clip_duration_s=clip_duration_s,
        fps=profile.fps,
        overlays=overlays,
    )
    return segment_hash(spec, profile, caption_style, vertical_mode)


def plan_render(
    timeline: Timeline,
    profile: RenderProfile,
    known_hashes: set[str],
    *,
    clip_sha256_by_asset: Mapping[UUID, str],
    clip_duration_by_asset: Mapping[UUID, float] | None = None,
    caption_style: CaptionStyle = CAPTION_STYLE,
    vertical_mode: str | None = None,
) -> list[SegmentPlan]:
    """Um `SegmentPlan` por peça da montagem, na ordem: cena aparada ou junção J(A,B) (F3-T13).

    A junção depende dos hashes completos das duas cenas (não dos trechos aparados), então
    editar A muda A', J(anterior,A) e J(A,B); B e J(B,C) continuam iguais.
    """
    plans: list[SegmentPlan] = []
    for piece in build_montage(timeline):
        if isinstance(piece, ScenePiece):
            digest = scene_digest(
                piece.entry,
                profile,
                clip_sha256_by_asset[piece.entry.clip.asset_id],
                caption_style=caption_style,
                vertical_mode=vertical_mode,
                clip_duration_s=(clip_duration_by_asset or {}).get(piece.entry.clip.asset_id, 0.0),
                overlays=tuple(
                    localize(
                        timeline.texts, piece.start_frame, piece.entry.frame_count, profile.fps
                    )
                ),
            )
            plans.append(
                SegmentPlan(
                    scene_id=piece.scene_id,
                    kind="scene",
                    segment_hash=digest,
                    cached=digest in known_hashes,
                )
            )
        else:
            digest = junction_hash(
                scene_digest(
                    piece.from_entry,
                    profile,
                    clip_sha256_by_asset[piece.from_entry.clip.asset_id],
                    caption_style=caption_style,
                    vertical_mode=vertical_mode,
                ),
                scene_digest(
                    piece.to_entry,
                    profile,
                    clip_sha256_by_asset[piece.to_entry.clip.asset_id],
                    caption_style=caption_style,
                    vertical_mode=vertical_mode,
                ),
                piece.d,
                piece.kind,
                profile,
            )
            plans.append(
                SegmentPlan(
                    scene_id=piece.from_scene_id,
                    kind="junction",
                    segment_hash=digest,
                    cached=digest in known_hashes,
                    to_scene_id=piece.to_scene_id,
                )
            )
    return plans


def summarize(plans: list[SegmentPlan]) -> dict[str, int]:
    """Contador para a UI: "re-render de X de Y segmentos" (F3-T02, passo 4)."""
    cached = sum(1 for plan in plans if plan.cached)
    return {"total": len(plans), "to_render": len(plans) - cached, "cached": cached}
