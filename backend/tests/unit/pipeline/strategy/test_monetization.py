"""Estágio frente ao YPP (F4-T07): funções puras, sem rede."""

from autochannel.pipeline.strategy.monetization import YppThresholds, ypp_progress

DEFAULT = YppThresholds()


def test_percentages_follow_the_ficha_example() -> None:
    progress = ypp_progress(640, 1900, 0, DEFAULT)
    assert progress.pct_subscribers == 64.0
    assert progress.pct_hours == 47.5
    assert progress.eligible_long is False


def test_long_form_eligible_exactly_at_the_limits() -> None:
    at_limit = ypp_progress(1000, 4000, 0, DEFAULT)
    assert at_limit.eligible_long is True
    assert at_limit.eta_days == 0

    just_below = ypp_progress(999, 4000, 0, DEFAULT)
    assert just_below.eligible_long is False


def test_shorts_are_evaluated_separately() -> None:
    progress = ypp_progress(10, 0, 10_000_000, DEFAULT)
    assert progress.eligible_shorts is True
    assert progress.eligible_long is False
    assert progress.pct_shorts == 100.0


def test_percentages_are_capped_at_100() -> None:
    progress = ypp_progress(5000, 9000, 0, DEFAULT)
    assert progress.pct_subscribers == 100.0
    assert progress.pct_hours == 100.0


def test_eta_is_limited_by_the_slowest_criterion() -> None:
    # Ficha: inscritos faltam 360 a +40/28d ≈ 252 dias; horas faltam 2100 a +150/28d = 392 dias.
    progress = ypp_progress(640, 1900, 0, DEFAULT, subs_growth_28d=40, hours_growth_28d=150)
    assert progress.eta_days == 392


def test_zero_growth_gives_no_eta() -> None:
    progress = ypp_progress(640, 1900, 0, DEFAULT, subs_growth_28d=0, hours_growth_28d=150)
    assert progress.eta_days is None


def test_overridden_threshold_changes_the_result() -> None:
    lower = YppThresholds(subscribers=500)
    assert ypp_progress(500, 4000, 0, lower).eligible_long is True
    assert ypp_progress(500, 4000, 0, DEFAULT).eligible_long is False


def test_ypp_limits_are_not_marked_as_verified() -> None:
    assert DEFAULT.verified_on == "pendente"


def test_thresholds_come_from_strategy_settings_with_defaults() -> None:
    from autochannel.pipeline.strategy.monetization import thresholds_from

    assert thresholds_from({}) == DEFAULT
    custom = thresholds_from({"ypp_subscribers": 500})
    assert custom.subscribers == 500
    assert custom.watch_hours_12m == 4000


def test_plan_follows_the_slowest_band() -> None:
    from autochannel.pipeline.strategy.monetization import plan_for

    low = plan_for(ypp_progress(10, 10, 0, DEFAULT))
    middle = plan_for(ypp_progress(500, 2000, 0, DEFAULT))
    high = plan_for(ypp_progress(900, 3900, 0, DEFAULT))
    assert "retenção" in low
    assert "Mantenha" in middle
    assert "prepare a solicitação" in high
    assert "prepare a solicitação" in plan_for(ypp_progress(1000, 4000, 0, DEFAULT))


def test_plan_never_states_eligibility_as_definitive() -> None:
    from autochannel.pipeline.strategy.monetization import plan_for

    plan = plan_for(ypp_progress(1000, 4000, 0, DEFAULT))
    assert "Você já cumpre" not in plan
    assert "parecem cumprir" in plan
    assert "confirme no Studio" in plan


def test_hidden_subscribers_are_not_zero() -> None:
    from autochannel.pipeline.strategy.monetization import plan_for

    progress = ypp_progress(None, 2000, 0, DEFAULT, hours_growth_28d=150)

    assert progress.subscribers_hidden is True
    assert progress.pct_subscribers is None
    assert progress.eligible_long is False
    assert progress.eta_days == 373  # (4000 - 2000) / (150 / 28), só pelas horas
    assert "Inscritos ocultos" in plan_for(progress)
    assert "Mantenha" in plan_for(progress)  # 50% de horas, não "foque" por causa de 0 inscritos
