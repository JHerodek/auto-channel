"""Matriz de distribuição (F5-T01, função pura, sem I/O).

Diz **o que vai para onde**: uma publicação por (conta e formato), com a variante de render que
o formato exige. Quem não pode ser publicado agora vira `blocked` com o motivo em pt-BR.
"""

import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Literal

# Valores fechados que a API expõe: o schema gerado deriva deles as opções da tela (F5-T30).
NetworkPlatform = Literal["youtube", "tiktok", "instagram", "facebook", "x"]
PublicationStatus = Literal[
    "queued", "uploading", "scheduled_remote", "private_unaudited", "uploaded", "failed"
]
AccountStatus = Literal["connected", "expiring", "error", "revoked", "disconnected"]

LONG_HORIZONTAL = "long_16x9"
SHORT_VERTICAL = "short_9x16"

# Ordem de preferência: a primeira variante disponível é a usada.
FORMAT_RULES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("youtube", "long", (LONG_HORIZONTAL,)),
    ("youtube", "short", (SHORT_VERTICAL,)),
    ("tiktok", "short", (SHORT_VERTICAL,)),
    ("instagram", "reel", (SHORT_VERTICAL,)),
    ("facebook", "reel", (SHORT_VERTICAL,)),
    ("x", "post", (SHORT_VERTICAL, LONG_HORIZONTAL)),
)

PLATFORMS_WITH_RULES = frozenset(platform for platform, _, _ in FORMAT_RULES)


@dataclass(frozen=True)
class AccountRef:
    id: uuid.UUID
    platform: str
    status: str  # connected | expiring | error | revoked | disconnected
    label: str = ""


@dataclass(frozen=True)
class PublicationPlan:
    production_id: uuid.UUID
    social_account_id: uuid.UUID
    platform: str
    format: str
    render_variant: str | None
    status: str  # ready | blocked
    reason: str | None = None


def _missing_render_reason(variants: tuple[str, ...]) -> str:
    if variants == (SHORT_VERTICAL,):
        return "falta o render vertical (9:16)"
    if variants == (LONG_HORIZONTAL,):
        return "falta o render horizontal (16:9)"
    return "falta um render compatível (16:9 ou 9:16)"


def plan_distribution(
    production_id: uuid.UUID,
    available_variants: Collection[str],
    accounts: Sequence[AccountRef],
    active_platforms: Collection[str] = PLATFORMS_WITH_RULES,
) -> list[PublicationPlan]:
    """Monta a matriz. `available_variants` são as variantes de render prontas da produção."""
    available = set(available_variants)
    active = set(active_platforms)
    plans: list[PublicationPlan] = []
    for account in accounts:
        for platform, format_, variants in FORMAT_RULES:
            if platform != account.platform:
                continue
            chosen = next((variant for variant in variants if variant in available), None)
            reason: str | None = None
            if account.status != "connected":
                reason = "a conta não está conectada; reconecte-a"
            elif platform not in active:
                reason = f"o adaptador de {platform} não está ativo"
            elif chosen is None:
                reason = _missing_render_reason(variants)
            plans.append(
                PublicationPlan(
                    production_id=production_id,
                    social_account_id=account.id,
                    platform=platform,
                    format=format_,
                    render_variant=chosen,
                    status="blocked" if reason else "ready",
                    reason=reason,
                )
            )
    return plans
