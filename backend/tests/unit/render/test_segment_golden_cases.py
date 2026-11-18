"""Casos golden extras do compilador (F1-T17b): legenda, 1080p e recuo de encoder."""

import json
import os
from pathlib import Path

from autochannel.render.ffmpeg.segment import build_segment_args
from autochannel.render.profile import RenderProfile, resolve_encoder
from autochannel.render.scene_spec import SceneSpec

GOLDEN_DIR = Path(__file__).resolve().parents[2] / "golden"


def _spec() -> SceneSpec:
    return SceneSpec(
        clip_sha256="a" * 64,
        clip_path=Path("clip.mp4"),
        in_s=0.0,
        motion="fit",
        frame_count=102,
        fps=30,
        clip_duration_s=5.0,
    )


def _check_golden(name: str, args: list[str]) -> None:
    path = GOLDEN_DIR / f"{name}.json"
    # Regerar só com UPDATE_GOLDEN=1 e revisão humana do diff.
    if os.environ.get("UPDATE_GOLDEN") == "1" or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(args, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    assert args == json.loads(path.read_text(encoding="utf-8"))


def test_subtitled_segment_matches_the_golden_file() -> None:
    args = build_segment_args(_spec(), RenderProfile(), "out.mp4", ass="seg.ass")

    graph = args[args.index("-vf") + 1]
    assert graph.endswith(",ass=seg.ass")
    _check_golden("segment_fit_ass", args)


def test_1080p_segment_matches_the_golden_file() -> None:
    profile = RenderProfile(width=1920, height=1080)

    args = build_segment_args(_spec(), profile, "out.mp4")

    graph = args[args.index("-vf") + 1]
    assert "scale=1920:1080" in graph
    assert "crop=1920:1080" in graph
    _check_golden("segment_fit_1080p", args)


def test_unknown_encoder_falls_back_to_libx264() -> None:
    encoder = resolve_encoder("h264_inexistente", frozenset({"libx264"}))

    assert encoder == "libx264"
    _check_golden(
        "segment_fit_encoder_fallback",
        build_segment_args(_spec(), RenderProfile(encoder=encoder), "out.mp4"),
    )
