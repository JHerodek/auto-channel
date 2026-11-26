"""Cota mensal de GB-s (F6-T03b, passo 2)."""

import pytest

from autochannel.render.backends.gbs import estimate_gb_s, estimate_seconds, lambda_allowed


def test_estimate_gb_s_for_3072_mb_and_60_seconds() -> None:
    assert estimate_gb_s(3072, 60) == 180.0


def test_estimate_seconds_follows_the_empirical_rule() -> None:
    # 300 quadros a 30 fps = 10 s de vídeo -> 40 s estimados
    assert estimate_seconds(300) == 40.0


@pytest.mark.parametrize(
    ("spent", "estimate", "cap", "expected"),
    [
        (299_900, 180, 300_000, False),  # 299.900 + 180 > 300.000
        (100_000, 180, 300_000, True),
        (300_000, 0.0, 300_000, True),  # exatamente no teto ainda cabe
    ],
)
def test_lambda_allowed_respects_the_cap(
    spent: float, estimate: float, cap: float, expected: bool
) -> None:
    assert lambda_allowed(spent, estimate, cap) is expected
