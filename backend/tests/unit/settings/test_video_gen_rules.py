import pytest
from pydantic import ValidationError

from autochannel.settings.schemas import VideoGenSettings


def test_veo_price_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        VideoGenSettings.model_validate({"veo": {"price_per_second_usd": 0}})


def test_timeout_must_stay_below_the_job_timeout() -> None:
    with pytest.raises(ValidationError):
        VideoGenSettings.model_validate({"timeout_min": 60})


def test_auto_rules_are_safe_by_default() -> None:
    settings = VideoGenSettings()
    assert settings.auto_scenes == ["hook"]
    assert settings.auto_paid is False


def test_read_only_aliases_follow_the_veo_values() -> None:
    settings = VideoGenSettings.model_validate(
        {"veo": {"price_per_second_usd": 0.2, "monthly_cap_usd": 3}}
    )
    dumped = settings.model_dump()
    assert dumped["price_per_second_usd"] == 0.2
    assert dumped["monthly_cap_usd"] == 3
    # a resolução reenvia o dump ao modelo: continua válido
    assert VideoGenSettings.model_validate(dumped).veo.price_per_second_usd == 0.2
