"""Estados da cota (F1-T28): ok, alert (≥ 80%) e full (≥ 100%)."""

import pytest

from autochannel.storage.retention import AssetFacts, ProductionFacts, plan_clean_cache
from autochannel.storage.usage import usage_state

MB = 1024 * 1024


@pytest.mark.parametrize(
    ("used", "expected"),
    [
        (799, "ok"),
        (800, "alert"),  # 80% em ponto: já é alerta
        (900, "alert"),
        (999, "alert"),
        (1000, "full"),  # 100% em ponto: cheio
        (2000, "full"),
    ],
)
def test_usage_state_thresholds(used: int, expected: str) -> None:
    assert usage_state(used, 1000) == expected


def test_zero_quota_is_full() -> None:
    assert usage_state(0, 0) == "full"


def test_clean_cache_skips_assets_of_an_active_production() -> None:
    import uuid
    from datetime import UTC, datetime, timedelta

    now = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
    pid = uuid.uuid4()
    active = ProductionFacts(production_id=pid, status="PRODUCING", last_activity=now)
    segment = AssetFacts(
        asset_id=uuid.uuid4(),
        kind="segment",
        role="",
        retention="ephemeral",
        size_bytes=10,
        productions=frozenset({pid}),
    )
    old = ProductionFacts(
        production_id=uuid.uuid4(), status="PUBLISHED", last_activity=now - timedelta(days=30)
    )
    old_segment = AssetFacts(
        asset_id=uuid.uuid4(),
        kind="segment",
        role="",
        retention="ephemeral",
        size_bytes=10,
        productions=frozenset({old.production_id}),
    )

    planned = {a.asset_id for a in plan_clean_cache([segment, old_segment], [active, old], now)}

    assert segment.asset_id not in planned
    assert old_segment.asset_id in planned
