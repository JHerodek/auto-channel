import json
import os
from pathlib import Path

import pytest

from autochannel.render.ffmpeg.segment import build_segment_args
from autochannel.render.profile import RenderProfile, variant_size
from autochannel.render.reframe import vertical_graph
from autochannel.render.scene_spec import SceneSpec

GOLDEN_DIR = Path(__file__).resolve().parents[2] / "golden"
VERTICAL = RenderProfile(width=720, height=1280)


def _spec() -> SceneSpec:
    return SceneSpec(
        clip_sha256="b" * 64,
        clip_path=Path("clip.mp4"),
        in_s=0.0,
        motion="fit",
        frame_count=60,
        fps=30,
        clip_duration_s=5.0,
    )


def _check_golden(name: str, args: list[str]) -> None:
    path = GOLDEN_DIR / f"{name}.json"
    if os.environ.get("UPDATE_GOLDEN") == "1" or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(args, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    assert args == json.loads(path.read_text(encoding="utf-8"))


def test_variant_sizes_match_the_plan() -> None:
    assert variant_size("short_9x16") == (720, 1280)
    assert variant_size("long_16x9") == (1280, 720)
    with pytest.raises(ValueError, match="desconhecid"):
        variant_size("square")


def test_blur_background_keeps_the_clip_in_front_over_a_blurred_fill() -> None:
    graph = vertical_graph("blur_bg", VERTICAL)
    assert "boxblur=20:2" in graph
    assert "force_original_aspect_ratio=increase" in graph
    # cor normalizada no fim do grafo (ADR-004): BT.709/tv, como todo segmento
    assert graph.endswith(f"{VERTICAL.color_filters()}[vout]")


def test_crop_center_uses_a_centred_crop_to_the_profile_size() -> None:
    assert vertical_graph("crop_center", VERTICAL) == (
        "[0:v]scale=-2:1280,crop=720:1280,fps=30,setsar=1,"
        "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,"
        "setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv[vout]"
    )


def test_unknown_mode_is_refused() -> None:
    with pytest.raises(ValueError, match="desconhecid"):
        vertical_graph("letterbox", VERTICAL)


def test_vertical_profile_hash_differs_from_landscape() -> None:
    assert VERTICAL.hash() != RenderProfile().hash()


def test_blur_background_segment_command_golden() -> None:
    args = build_segment_args(_spec(), VERTICAL, "out.mp4", vertical_mode="blur_bg")
    assert "-vf" not in args
    assert args[args.index("-map") + 1] == "[vout]"
    _check_golden("vertical_blur_bg", args)


def test_crop_center_segment_command_golden() -> None:
    args = build_segment_args(_spec(), VERTICAL, "out.mp4", vertical_mode="crop_center")
    _check_golden("vertical_crop_center", args)
