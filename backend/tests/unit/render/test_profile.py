import hashlib
import itertools
import json
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from autochannel.render import profile as profile_module
from autochannel.render.errors import RenderError
from autochannel.render.ffmpeg.binaries import ffmpeg_version
from autochannel.render.ffmpeg.run import Completed
from autochannel.render.profile import (
    RenderProfile,
    available_encoders,
    build_profile,
    parse_encoders,
    profile_from_settings,
    resolve_encoder,
    verify_hardware_encoders,
)
from autochannel.settings.schemas import RenderSettings, VideoSettings


def test_hash_is_stable_and_includes_the_ffmpeg_version() -> None:
    profile = RenderProfile()
    assert profile.hash() == RenderProfile().hash()
    assert len(profile.hash()) == 64
    assert ffmpeg_version() == "8.1.3"


def test_changing_fps_changes_the_hash() -> None:
    assert RenderProfile(fps=30).hash() != RenderProfile(fps=24).hash()


def test_normalization_tags_bt709_limited_range_on_every_encode() -> None:
    """ADR-004: a cor é parte da normalização rígida; as tags vão no encode de todo segmento."""
    args = RenderProfile().normalization_args()
    pairs = dict(itertools.pairwise(args))
    assert pairs["-colorspace"] == "bt709"
    assert pairs["-color_primaries"] == "bt709"
    assert pairs["-color_trc"] == "bt709"
    assert pairs["-color_range"] == "tv"


def test_color_filters_convert_matrix_and_range_then_tag_the_frames() -> None:
    assert RenderProfile().color_filters() == (
        "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,"
        "setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv"
    )


def test_color_recipe_invalidates_the_old_profile_hash() -> None:
    """O hash do perfil sem a receita de cor (até a correção) não pode ser servido de novo."""
    old_fields = {
        "width": 1280,
        "height": 720,
        "fps": 30,
        "encoder": "libx264",
        "preset": "veryfast",
        "crf": 23,
        "gop": 60,
        "pix_fmt": "yuv420p",
        "h264_profile": "high",
        "h264_level": "4.1",
        "timescale": 90000,
    }
    old_payload = json.dumps(
        {"profile": old_fields, "ffmpeg": ffmpeg_version()}, sort_keys=True, separators=(",", ":")
    )
    old_hash = hashlib.sha256(old_payload.encode("utf-8")).hexdigest()
    assert RenderProfile().hash() != old_hash


def test_bumping_the_color_recipe_changes_the_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    before = RenderProfile().hash()
    monkeypatch.setattr(profile_module, "COLOR_RECIPE_VERSION", 999)
    assert RenderProfile().hash() != before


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


ENCODERS_OUTPUT = """Encoders:
 V..... = Video
 ------
 V....D libx264              libx264 H.264 (codec h264)
 V....D h264_nvenc           NVIDIA NVENC H.264 encoder (codec h264)
 A....D aac                  AAC (Advanced Audio Coding)
"""


@pytest.fixture(autouse=True)
def _fresh_encoder_cache() -> Iterator[None]:
    profile_module.clear_encoder_cache()
    yield
    profile_module.clear_encoder_cache()


def _fake_probe(monkeypatch: pytest.MonkeyPatch, encoders: frozenset[str]) -> list[int]:
    calls: list[int] = []

    async def probe() -> frozenset[str]:
        calls.append(1)
        return encoders

    monkeypatch.setattr(profile_module, "_probe_encoders", probe)
    return calls


def test_parse_encoders_keeps_only_video_encoders() -> None:
    assert parse_encoders(ENCODERS_OUTPUT) == {"libx264", "h264_nvenc"}


async def test_encoders_are_detected_once(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _fake_probe(monkeypatch, frozenset({"libx264", "h264_nvenc"}))

    assert await available_encoders() == {"libx264", "h264_nvenc"}
    assert await available_encoders() == {"libx264", "h264_nvenc"}
    assert len(calls) == 1


async def test_failed_detection_falls_back_to_libx264_without_caching(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def broken() -> frozenset[str]:
        raise RenderError("ffmpeg quebrou")

    monkeypatch.setattr(profile_module, "_probe_encoders", broken)
    assert await available_encoders() == {"libx264"}

    calls = _fake_probe(monkeypatch, frozenset({"libx264", "h264_nvenc"}))
    assert "h264_nvenc" in await available_encoders()
    assert len(calls) == 1


async def test_build_profile_uses_the_configured_encoder_when_available(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fake_probe(monkeypatch, frozenset({"libx264", "h264_nvenc"}))

    profile = await build_profile(RenderSettings(encoder="h264_nvenc"), VideoSettings())

    assert profile.encoder == "h264_nvenc"


async def test_build_profile_falls_back_to_libx264_when_encoder_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fake_probe(monkeypatch, frozenset({"libx264"}))

    profile = await build_profile(RenderSettings(encoder="h264_nvenc"), VideoSettings())

    assert profile.encoder == "libx264"


async def test_profile_hash_is_the_same_for_timeline_and_segments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Timeline e segmentos montam o perfil pelo mesmo caminho: mesma máquina, mesmo hash."""
    _fake_probe(monkeypatch, frozenset({"libx264", "h264_nvenc"}))
    render, video = RenderSettings(encoder="h264_nvenc"), VideoSettings()

    for_timeline = await build_profile(render, video)
    for_segments = await build_profile(render, video)

    assert for_timeline.hash() == for_segments.hash()
    assert for_timeline.hash() != profile_from_settings(render, video).hash()


def test_pipeline_modules_never_build_profiles_without_detected_encoders() -> None:
    root = Path(profile_module.__file__).resolve().parents[1]
    offenders = [
        path.name
        for path in (root / "pipeline").glob("*.py")
        if re.search(r"\bprofile_from_settings\b", path.read_text(encoding="utf-8"))
    ]
    assert offenders == []


async def test_hardware_encoders_are_kept_only_when_the_test_encode_works() -> None:
    tried: list[str] = []

    async def runner(args: list[str], *, timeout_s: float) -> Completed:
        encoder = args[args.index("-c:v") + 1]
        tried.append(encoder)
        assert timeout_s <= 15
        if encoder == "h264_nvenc":
            raise RenderError("Cannot load libcuda.so.1")
        return Completed(0, b"", "")

    listed = frozenset({"libx264", "h264_nvenc", "h264_qsv", "libvpx"})
    usable = await verify_hardware_encoders(listed, runner=runner)

    assert usable == {"libx264", "h264_qsv", "libvpx"}
    assert tried == ["h264_nvenc", "h264_qsv"]  # libx264 não é testado


async def test_probe_drops_hardware_encoders_without_gpu(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_list(args: list[str], *, timeout_s: float) -> Completed:
        if "-encoders" in args:
            return Completed(0, ENCODERS_OUTPUT.encode(), "")
        raise RenderError("sem GPU")

    monkeypatch.setattr(profile_module, "run_checked", fake_list)
    monkeypatch.setattr(profile_module, "ffmpeg_path", lambda: Path("/fake/ffmpeg"))
    assert await available_encoders() == {"libx264"}
    profile = await build_profile(RenderSettings(encoder="h264_nvenc"), VideoSettings())
    assert profile.encoder == "libx264"
