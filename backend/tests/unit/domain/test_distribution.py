"""Matriz de distribuição (F5-T01): função pura, testes em tabela."""

import uuid

import pytest

from autochannel.domain.distribution import AccountRef, PublicationPlan, plan_distribution

PRODUCTION = uuid.uuid4()
YT = AccountRef(id=uuid.uuid4(), platform="youtube", status="connected", label="Canal")
TT = AccountRef(id=uuid.uuid4(), platform="tiktok", status="connected", label="TikTok")


def _by(plans: list[PublicationPlan], platform: str, format_: str) -> PublicationPlan:
    return next(p for p in plans if p.platform == platform and p.format == format_)


def test_long_only_marks_tiktok_blocked_and_youtube_long_ready() -> None:
    plans = plan_distribution(PRODUCTION, {"long_16x9"}, [YT, TT])

    youtube_long = _by(plans, "youtube", "long")
    assert youtube_long.status == "ready"
    assert youtube_long.render_variant == "long_16x9"
    assert youtube_long.social_account_id == YT.id

    tiktok_short = _by(plans, "tiktok", "short")
    assert tiktok_short.status == "blocked"
    assert "falta o render vertical" in (tiktok_short.reason or "")


@pytest.mark.parametrize(
    ("status", "expected"),
    [("connected", "ready"), ("revoked", "blocked"), ("expiring", "blocked")],
)
def test_account_status_decides_readiness(status: str, expected: str) -> None:
    account = AccountRef(id=uuid.uuid4(), platform="tiktok", status=status)
    plans = plan_distribution(PRODUCTION, {"short_9x16"}, [account])
    assert plans[0].status == expected


def test_x_post_accepts_either_render() -> None:
    account = AccountRef(id=uuid.uuid4(), platform="x", status="connected")
    plans = plan_distribution(PRODUCTION, {"long_16x9"}, [account], active_platforms={"x"})
    assert plans[0].render_variant == "long_16x9"
    assert plans[0].status == "ready"


def test_inactive_adapter_blocks_with_reason() -> None:
    account = AccountRef(id=uuid.uuid4(), platform="x", status="connected")
    plans = plan_distribution(PRODUCTION, {"short_9x16"}, [account], active_platforms=set())
    assert plans[0].status == "blocked"
    assert "não está ativo" in (plans[0].reason or "")


def test_one_row_per_account_and_format() -> None:
    plans = plan_distribution(PRODUCTION, {"long_16x9", "short_9x16"}, [YT, TT])
    keys = [(p.social_account_id, p.format) for p in plans]
    assert len(keys) == len(set(keys)) == 3  # YT long, YT short, TT short


def test_x_is_blocked_while_its_adapter_is_inactive() -> None:
    # F5-T09: sem adaptador ativo, o X nunca vira "ready", mesmo com a conta e o render prontos.
    account = AccountRef(id=uuid.uuid4(), platform="x", status="connected")
    plans = plan_distribution(
        PRODUCTION, {"short_9x16"}, [account], active_platforms={"youtube", "tiktok"}
    )
    assert [(p.status, p.reason) for p in plans] == [("blocked", "o adaptador de x não está ativo")]
