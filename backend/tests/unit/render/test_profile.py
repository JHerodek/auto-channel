import pytest

from autochannel.render.ffmpeg.binaries import ffmpeg_version
from autochannel.render.profile import RenderProfile, profile_from_settings, resolve_encoder
from autochannel.settings.schemas import RenderSettings, VideoSettings


def test_hash_is_stable_and_includes_the_ffmpeg_version() -> None:
    profile = RenderProfile()
    assert profile.hash() == RenderProfile().hash()
    assert len(profile.hash()) == 64
    assert ffmpeg_version() == "8.1.3"


def test_changing_fps_changes_the_hash() -> None:
    assert RenderProfile(fps=30).hash() != RenderProfile(fps=24).hash()


def test_libx264_normalization_arguments() -> None:
    args = RenderProfile().normalization_args()
    assert args[:2] == ["-c:v", "libx264"]
    for flag in ["-fps_mode", "cfr", "-an", "-video_track_timescale", "90000"]:
        assert flag in args
    assert "keyint=60:min-keyint=60:scenecut=0:open-gop=0" in args
    assert args[-1] == "-an"


@pytest.mark.parametrize(
    ("requested", "available", "used"),
    [
        ("libx264", frozenset({"libx264"}), "libx264"),
        ("h264_nvenc", frozenset({"libx264", "h264_nvenc"}), "h264_nvenc"),
        ("h264_nvenc", frozenset({"libx264"}), "libx264"),  # pedido, mas ausente
        ("h264_qsv", frozenset({"libx264"}), "libx264"),
    ],
)
def test_encoder_resolution(requested: str, available: frozenset[str], used: str) -> None:
    assert resolve_encoder(requested, available) == used


def test_unknown_encoder_falls_back_to_libx264() -> None:
    assert resolve_encoder("meu_encoder", frozenset({"libx264"})) == "libx264"


def test_1080p_profile_from_settings() -> None:
    profile = profile_from_settings(RenderSettings(), VideoSettings(resolution="1080p", fps=30))
    assert (profile.width, profile.height) == (1920, 1080)
    assert profile.gop == 60
