"""Regra automática do visual por tipo de cena (F3-T27): ComfyUI → Veo → stock.

Função pura: recebe a configuração e o estado do momento e devolve a escolha. O I/O (alcançar o
ComfyUI, ler o orçamento) fica com quem chama (`assets.resolve`). Nunca escolhe provedor pago sem
o opt-in `auto_paid`, sem orçamento ou sem segundos de sobra na produção.
"""

from dataclasses import dataclass
from typing import Literal

from autochannel.settings.schemas import VideoGenSettings


@dataclass(frozen=True)
class AutoState:
    comfy_reachable: bool
    budget_ok: bool  # o custo de um clipe do Veo cabe no teto mensal
    production_seconds_left: int  # segundos de Veo que ainda cabem na produção


@dataclass(frozen=True)
class VisualChoice:
    source: Literal["stock", "ai_video", "keep"]
    provider: str | None = None


STOCK = VisualChoice("stock")


def choose_visual(
    scene_section: str,
    cfg: VideoGenSettings,
    state: AutoState,
    *,
    locked: bool = False,
    has_override: bool = False,
) -> VisualChoice:
    """Escolhe a origem do visual. Cena travada ou com clipe próprio não muda (`keep`)."""
    if locked or has_override:
        return VisualChoice("keep")
    if not cfg.enabled or scene_section not in cfg.auto_scenes:
        return STOCK
    for provider in cfg.preferred:
        if provider == "comfyui" and state.comfy_reachable:
            return VisualChoice("ai_video", "comfyui")
        if (
            provider == "veo"
            and cfg.auto_paid
            and state.budget_ok
            and state.production_seconds_left >= cfg.veo.clip_seconds
        ):
            return VisualChoice("ai_video", "veo")
    return STOCK
