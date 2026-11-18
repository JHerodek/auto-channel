"""Política de retenção (F1-T28): tabela de casos com `now` fixo."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from autochannel.storage.retention import AssetFacts, ProductionFacts, plan_cleanup

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
PROD = uuid.UUID("00000000-0000-0000-0000-00000000000a")
OTHER = uuid.UUID("00000000-0000-0000-0000-00000000000b")


def _asset(
    kind: str,
    *,
    role: str = "",
    retention: str = "until_published",
    productions: frozenset[uuid.UUID] = frozenset({PROD}),
) -> AssetFacts:
    return AssetFacts(
        asset_id=uuid.uuid4(),
        kind=kind,
        role=role,
        retention=retention,
        size_bytes=1000,
        productions=productions,
    )


def _prod(status: str, days_ago: float, pid: uuid.UUID = PROD) -> ProductionFacts:
    return ProductionFacts(
        production_id=pid,
        status=status,
        last_activity=NOW - timedelta(days=days_ago),
    )


def _reasons(assets: list[AssetFacts], productions: list[ProductionFacts]) -> dict[uuid.UUID, str]:
    return {a.asset_id: a.reason for a in plan_cleanup(assets, productions, NOW)}


@pytest.mark.parametrize(
    ("status", "days_ago", "asset_kwargs", "expected"),
    [
        # Publicada há 3 dias: segmentos saem já, o render fica
        ("PUBLISHED", 3, {"kind": "segment"}, True),
        ("PUBLISHED", 3, {"kind": "render"}, False),
        # Publicada há 8 dias: o render também sai
        ("PUBLISHED", 8, {"kind": "render"}, True),
        # Narração de produção publicada: fica
        ("PUBLISHED", 8, {"kind": "audio", "role": "voice"}, False),
        # Arquivada: tudo sai
        ("ARCHIVED", 1, {"kind": "render"}, True),
        ("ARCHIVED", 1, {"kind": "audio", "role": "voice"}, True),
        # Sem atividade há 15 dias (não publicada): mídia baixada sai, roteiro/narração ficam
        ("PRODUCING", 15, {"kind": "video", "role": "stock"}, True),
        ("PRODUCING", 15, {"kind": "audio", "role": "voice"}, False),
        ("PRODUCING", 13, {"kind": "video", "role": "stock"}, False),
        # Falha há 8 dias: intermediário sai; falha há 3 dias: fica
        ("FAILED", 8, {"kind": "segment"}, True),
        ("FAILED", 3, {"kind": "segment"}, False),
        # Permanente nunca sai
        ("ARCHIVED", 1, {"kind": "image", "retention": "permanent"}, False),
    ],
)
def test_single_production_rules(
    status: str, days_ago: float, asset_kwargs: dict[str, str], expected: bool
) -> None:
    asset = _asset(**asset_kwargs)  # type: ignore[arg-type]

    reasons = _reasons([asset], [_prod(status, days_ago)])

    assert (asset.asset_id in reasons) is expected


def test_asset_shared_with_an_active_production_is_never_deleted() -> None:
    shared = _asset("segment", productions=frozenset({PROD, OTHER}))
    productions = [_prod("ARCHIVED", 1), _prod("PRODUCING", 0.5, pid=OTHER)]

    assert shared.asset_id not in _reasons([shared], productions)


def test_asset_shared_only_with_finished_productions_follows_the_rules() -> None:
    shared = _asset("segment", productions=frozenset({PROD, OTHER}))
    productions = [_prod("PUBLISHED", 3), _prod("PUBLISHED", 2, pid=OTHER)]

    assert shared.asset_id in _reasons([shared], productions)


def test_orphan_intermediate_is_planned_but_orphan_media_is_kept() -> None:
    orphan_segment = _asset("segment", productions=frozenset())
    orphan_video = _asset("video", productions=frozenset())

    reasons = _reasons([orphan_segment, orphan_video], [])

    assert orphan_segment.asset_id in reasons
    assert orphan_video.asset_id not in reasons
