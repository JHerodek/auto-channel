from autochannel.render.backends.gbs import estimate_gb_s, lambda_allowed


def test_estimate_is_memory_times_seconds() -> None:
    assert estimate_gb_s(3072, 60) == 180.0


def test_over_cap_is_refused() -> None:
    assert lambda_allowed(299_900, estimate_gb_s(3072, 60), 300_000) is False


def test_under_cap_is_allowed() -> None:
    assert lambda_allowed(100_000, estimate_gb_s(3072, 60), 300_000) is True
