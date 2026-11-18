"""Política de retenção por estado (ARQUITETURA §4.7, F1-T28). Função pura: decide, não apaga.

Regras (com `now` recebido por parâmetro, para o teste fixar a data):
- asset compartilhado por produção ativa: nunca apaga;
- `permanent` (logos, fontes, músicas enviadas pelo usuário): nunca apaga;
- `ARCHIVED`: apaga tudo;
- `PUBLISHED`/`EXPORTED`: intermediários já; `render` depois de 7 dias;
- intermediário órfão (sem produção) só sai após a carência de 24 h desde a criação do asset
  (um arquivo recém-ingerido ainda pode estar prestes a ganhar vínculo);
- sem atividade há 14 dias (fora de publicada) ou `FAILED` há 7 dias: intermediários e mídia
  baixada; roteiro, narração, thumbnails e metadados ficam.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

ORPHAN_GRACE = timedelta(hours=24)
INACTIVE_AFTER = timedelta(days=14)
FAILED_AFTER = timedelta(days=7)
RENDER_AFTER_PUBLISH = timedelta(days=7)
TERMINAL = frozenset({"PUBLISHED", "EXPORTED", "ARCHIVED", "FAILED"})
DOWNLOADED_KINDS = frozenset({"video", "image", "audio", "music"})
KEPT_ROLES = frozenset({"voice", "narration"})
INTERMEDIATE_ROLES = frozenset({"poster", "mezzanine", "segment"})


@dataclass(frozen=True)
class AssetFacts:
    asset_id: uuid.UUID
    kind: str
    role: str
    retention: str
    size_bytes: int
    productions: frozenset[uuid.UUID]
    # Criação do asset (UTC). Desconhecida (None) conta como recente: nunca apaga órfão.
    created_at: datetime | None = None


@dataclass(frozen=True)
class ProductionFacts:
    production_id: uuid.UUID
    status: str
    last_activity: datetime


@dataclass(frozen=True)
class CleanupAction:
    asset_id: uuid.UUID
    reason: str


def _is_intermediate(asset: AssetFacts) -> bool:
    return (
        asset.kind == "segment"
        or asset.retention == "ephemeral"
        or asset.role in INTERMEDIATE_ROLES
    )


def _is_active(production: ProductionFacts, now: datetime) -> bool:
    return production.status not in TERMINAL and now - production.last_activity < INACTIVE_AFTER


def _past_grace(asset: AssetFacts, now: datetime, grace: timedelta) -> bool:
    return asset.created_at is not None and now - asset.created_at >= grace


def _reason_for(
    asset: AssetFacts, owners: list[ProductionFacts], now: datetime, grace: timedelta
) -> str | None:
    if asset.retention == "permanent":
        return None
    if any(_is_active(owner, now) for owner in owners) and len(owners) > 1:
        return None  # compartilhado com uma produção ativa
    if not owners:
        # Órfão: só intermediário sem dono é lixo.
        if _is_intermediate(asset) and _past_grace(asset, now, grace):
            return "órfão intermediário"
        return None
    statuses = {owner.status for owner in owners}
    if statuses == {"ARCHIVED"}:
        return "produção arquivada"
    if statuses <= {"PUBLISHED", "EXPORTED"}:
        if _is_intermediate(asset):
            return "intermediário de produção publicada"
        newest = max(owner.last_activity for owner in owners)
        if asset.kind == "render" and now - newest >= RENDER_AFTER_PUBLISH:
            return "render de produção publicada há mais de 7 dias"
        return None
    stale = [owner for owner in owners if not _is_active(owner, now)]
    if not stale or len(stale) != len(owners):
        return None
    failed = [owner for owner in stale if owner.status == "FAILED"]
    if failed and now - max(owner.last_activity for owner in failed) < FAILED_AFTER:
        return None
    if asset.kind in DOWNLOADED_KINDS and asset.role not in KEPT_ROLES:
        return "mídia baixada de produção sem atividade"
    if _is_intermediate(asset):
        return "intermediário de produção sem atividade"
    return None


def plan_cleanup(
    assets: list[AssetFacts],
    productions: list[ProductionFacts],
    now: datetime,
    *,
    orphan_grace: timedelta = ORPHAN_GRACE,
) -> list[CleanupAction]:
    by_id = {production.production_id: production for production in productions}
    actions: list[CleanupAction] = []
    for asset in assets:
        owners = [by_id[pid] for pid in asset.productions if pid in by_id]
        reason = _reason_for(asset, owners, now, orphan_grace)
        if reason is not None:
            actions.append(CleanupAction(asset_id=asset.asset_id, reason=reason))
    return actions


def plan_clean_cache(
    assets: list[AssetFacts],
    productions: list[ProductionFacts],
    now: datetime,
    *,
    orphan_grace: timedelta = ORPHAN_GRACE,
) -> list[CleanupAction]:
    """Limpar cache de mídia: só o que se regenera (intermediários), nunca de produção ativa."""
    by_id = {production.production_id: production for production in productions}
    actions: list[CleanupAction] = []
    for asset in assets:
        if asset.retention == "permanent" or not _is_intermediate(asset):
            continue
        owners = [by_id[pid] for pid in asset.productions if pid in by_id]
        if any(_is_active(owner, now) for owner in owners):
            continue
        if not owners and not _past_grace(asset, now, orphan_grace):
            continue  # órfão recém-criado: dentro da carência
        actions.append(CleanupAction(asset_id=asset.asset_id, reason="cache de mídia regenerável"))
    return actions
