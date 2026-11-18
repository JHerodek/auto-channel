import json
import os
from pathlib import Path

from autochannel.render.ffmpeg.segment import build_segment_args, escape_filter_path
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec

GOLDEN_DIR = Path(__file__).resolve().parents[2] / "golden"


def _spec(**overrides: object) -> SceneSpec:
    values: dict[str, object] = {
        "clip_sha256": "a" * 64,
        "clip_path": Path("clip.mp4"),
        "in_s": 0.0,
        "motion": "fit",
        "frame_count": 102,
        "fps": 30,
        "clip_duration_s": 5.0,
    }
    values.update(overrides)
    return SceneSpec(**values)  # type: ignore[arg-type]


def _check_golden(name: str, args: list[str]) -> None:
    path = GOLDEN_DIR / f"{name}.json"
    # Regerar só com UPDATE_GOLDEN=1 e revisão humana do diff.
    if os.environ.get("UPDATE_GOLDEN") == "1" or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(args, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    assert args == json.loads(path.read_text(encoding="utf-8"))


def test_fit_segment_has_exact_frame_count_and_normalization() -> None:
    args = build_segment_args(_spec(), RenderProfile(), "out.mp4")

    assert args[args.index("-frames:v") + 1] == "102"
    assert "-stream_loop" not in args
    assert args[args.index("-r") + 1] == "30"
    assert args[args.index("-pix_fmt") + 1] == "yuv420p"
    assert "-an" in args
    assert args[-1] == "out.mp4"


def test_clip_shorter_than_the_scene_loops_before_the_input() -> None:
    args = build_segment_args(_spec(clip_duration_s=1.0), RenderProfile(), "out.mp4")

    assert args[args.index("-stream_loop") + 1] == "-1"
    assert args.index("-stream_loop") < args.index("-i")


def test_in_point_is_seeked_before_the_input() -> None:
    args = build_segment_args(_spec(in_s=2.5), RenderProfile(), "out.mp4")

    assert args[args.index("-ss") + 1] == "2.5"
    assert args.index("-ss") < args.index("-i")


def test_ken_burns_zooms_an_image_for_exactly_the_scene_frames() -> None:
    spec = _spec(motion="ken_burns", clip_path=Path("foto.jpg"), frame_count=47)

    args = build_segment_args(spec, RenderProfile(), "out.mp4")

    assert args[args.index("-loop") + 1] == "1"
    graph = args[args.index("-vf") + 1]
    assert "zoompan=" in graph
    assert "/47" in graph
    assert args[args.index("-frames:v") + 1] == "47"


def test_subtitles_are_appended_with_an_escaped_windows_path() -> None:
    args = build_segment_args(_spec(), RenderProfile(), "out.mp4", ass=r"C:\dados\seg.ass")

    graph = args[args.index("-vf") + 1]
    assert graph.endswith("ass=C\\:/dados/seg.ass")


def test_escape_filter_path_handles_backslashes_and_colons() -> None:
    assert escape_filter_path(r"C:\dados\seg.ass") == "C\\:/dados/seg.ass"


def test_fit_segment_matches_the_golden_file() -> None:
    _check_golden("segment_fit", build_segment_args(_spec(), RenderProfile(), "out.mp4"))


def test_looped_fit_segment_matches_the_golden_file() -> None:
    spec = _spec(clip_duration_s=1.0)
    _check_golden("segment_fit_loop", build_segment_args(spec, RenderProfile(), "out.mp4"))


def test_ken_burns_segment_matches_the_golden_file() -> None:
    spec = _spec(motion="ken_burns", clip_path=Path("foto.jpg"), frame_count=47)
    _check_golden("segment_ken_burns", build_segment_args(spec, RenderProfile(), "out.mp4"))
