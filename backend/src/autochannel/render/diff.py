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
from autochannel.render.hashing import segment_hash
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec
from autochannel.render.timeline import SceneEntry, Timeline


@dataclass(frozen=True)
class SegmentPlan:
    scene_id: UUID
    kind: Literal["scene", "junction"]
    segment_hash: str
    cached: bool  # já existe asset com esse hash (em qualquer render do projeto)


def scene_digest(
    entry: SceneEntry,
    profile: RenderProfile,
    clip_sha256: str,
    *,
    caption_style: CaptionStyle = CAPTION_STYLE,
    vertical_mode: str | None = None,
) -> str:
    """Mesmo cálculo do job `render.segment`, sem tocar no disco (o caminho do clipe não entra)."""
    spec = SceneSpec.from_entry(
        entry,
        clip_sha256=clip_sha256,
        clip_path=Path(),
        clip_duration_s=0.0,
        fps=profile.fps,
    )
    return segment_hash(spec, profile, caption_style, vertical_mode)


def plan_render(
    timeline: Timeline,
    profile: RenderProfile,
    known_hashes: set[str],
    *,
    clip_sha256_by_asset: Mapping[UUID, str],
    caption_style: CaptionStyle = CAPTION_STYLE,
    vertical_mode: str | None = None,
) -> list[SegmentPlan]:
    """Um `SegmentPlan` por cena, na ordem da timeline. `cached` = o hash já está pronto."""
    plans: list[SegmentPlan] = []
    for entry in timeline.scenes:
        digest = scene_digest(
            entry,
            profile,
            clip_sha256_by_asset[entry.clip.asset_id],
            caption_style=caption_style,
            vertical_mode=vertical_mode,
        )
        plans.append(
            SegmentPlan(
                scene_id=entry.scene_id,
                kind="scene",
                segment_hash=digest,
                cached=digest in known_hashes,
            )
        )
    return plans


def summarize(plans: list[SegmentPlan]) -> dict[str, int]:
    """Contador para a UI: "re-render de X de Y segmentos" (F3-T02, passo 4)."""
    cached = sum(1 for plan in plans if plan.cached)
    return {"total": len(plans), "to_render": len(plans) - cached, "cached": cached}
