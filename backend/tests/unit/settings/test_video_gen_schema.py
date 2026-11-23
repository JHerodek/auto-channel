import pytest
from pydantic import ValidationError

from autochannel.settings.schemas import VideoGenSettings


def test_video_generation_is_off_by_default() -> None:
    assert VideoGenSettings().enabled is False


def test_veo_preferred_without_model_is_refused() -> None:
    with pytest.raises(ValidationError):
        VideoGenSettings.model_validate({"enabled": True, "preferred": ["veo"]})


def test_veo_with_a_model_is_accepted() -> None:
    settings = VideoGenSettings.model_validate(
        {"enabled": True, "preferred": ["veo"], "veo": {"model": "modelo-oficial-informado"}}
    )
    assert settings.veo.clip_seconds == 5
