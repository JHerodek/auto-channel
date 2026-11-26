import json
import os
from pathlib import Path

from autochannel.render.ffmpeg.argcheck import escape_filter_path
from autochannel.render.ffmpeg.segment import build_segment_args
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
    # clipe longo o bastante para não entrar em loop: o ponto de entrada é um -ss comum
    args = build_segment_args(_spec(in_s=2.5, clip_duration_s=10.0), RenderProfile(), "out.mp4")

    assert args[args.index("-ss") + 1] == "2.5"
    assert args.index("-ss") < args.index("-i")


def test_a_looped_entry_is_trimmed_after_the_loop_not_seeked() -> None:
    # entrada além do fim da fonte (laço): o trim vem depois do laço, da posição da cena
    args = build_segment_args(
        _spec(in_s=1.5, clip_duration_s=1.0, frame_count=30), RenderProfile(), "out.mp4"
    )

    assert "-ss" not in args
    assert args[args.index("-stream_loop") + 1] == "-1"
    graph = args[args.index("-vf") + 1]
    assert graph.index("fps=") < graph.index("trim=start_frame=45")


def test_ken_burns_continues_the_zoom_of_a_trimmed_image() -> None:
    spec = _spec(
        motion="ken_burns",
        clip_path=Path("foto.jpg"),
        frame_count=30,
        zoom_head=30,
        zoom_total=60,
    )

    args = build_segment_args(spec, RenderProfile(), "out.mp4")

    assert "(on+30)/60" in args[args.index("-vf") + 1]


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
    assert graph.endswith("ass=C\\\\:/dados/seg.ass")


def test_escape_filter_path_handles_backslashes_and_colons() -> None:
    assert escape_filter_path(r"C:\dados\seg.ass") == "C\\\\:/dados/seg.ass"


def test_escape_filter_path_covers_graph_and_option_separators() -> None:
    assert escape_filter_path("/a,b;c[d]/x.ass") == "/a\\,b\\;c\\[d\\]/x.ass"
    assert escape_filter_path("/a'b=c/x.ass") == "/a\\\\\\'b\\\\=c/x.ass"


def test_clip_remaining_after_the_in_point_decides_the_loop() -> None:
    # 3 s de clipe, entrada em 2 s: sobra 1 s, a cena de 3 s (90 quadros) precisa de loop.
    args = build_segment_args(
        _spec(clip_duration_s=3.0, in_s=2.0, frame_count=90), RenderProfile(), "o.mp4"
    )
    assert "-stream_loop" in args


def test_ken_burns_crops_the_prescale_to_the_video_aspect() -> None:
    spec = _spec(motion="ken_burns", clip_path=Path("foto.jpg"))
    graph = build_segment_args(spec, RenderProfile(), "out.mp4")
    vf = graph[graph.index("-vf") + 1]
    assert vf.startswith("scale=2560:1440:force_original_aspect_ratio=increase,crop=2560:1440,")


def test_fit_segment_matches_the_golden_file() -> None:
    _check_golden("segment_fit", build_segment_args(_spec(), RenderProfile(), "out.mp4"))


def test_looped_fit_segment_matches_the_golden_file() -> None:
    spec = _spec(clip_duration_s=1.0)
    _check_golden("segment_fit_loop", build_segment_args(spec, RenderProfile(), "out.mp4"))


def test_ken_burns_segment_matches_the_golden_file() -> None:
    spec = _spec(motion="ken_burns", clip_path=Path("foto.jpg"), frame_count=47)
    _check_golden("segment_ken_burns", build_segment_args(spec, RenderProfile(), "out.mp4"))
