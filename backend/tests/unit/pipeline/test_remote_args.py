import uuid
from pathlib import Path

from autochannel.pipeline.render_segments import SegmentPlan, remote_args
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec


def _plan(ass_text: str | None) -> SegmentPlan:
    spec = SceneSpec(
        clip_sha256="a" * 64,
        clip_path=Path("C:/local/clip.mp4"),
        in_s=0.0,
        motion="fit",
        frame_count=90,
        fps=30,
        clip_duration_s=5.0,
    )
    return SegmentPlan(
        render_id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        scene_id=uuid.uuid4(),
        position=0,
        frame_count=90,
        spec=spec,
        profile=RenderProfile(width=1280, height=720, fps=30, encoder="h264_nvenc"),
        vertical_mode=None,
        digest="d" * 64,
        clip_path=Path("C:/local/clip.mp4"),
        ass_text=ass_text,
    )


def test_remote_args_use_placeholders_and_no_local_path() -> None:
    args = remote_args(_plan(ass_text="[Script Info]\n"))
    joined = " ".join(args)
    assert args[args.index("-i") + 1] == "{input0}"
    assert "ass={input1}:fontsdir={fonts}" in joined
    assert args[-1] == "{output}"
    assert "C:/local" not in joined
    assert "libx264" in args
    assert "h264_nvenc" not in args


def test_remote_args_without_captions_has_no_ass_placeholder() -> None:
    args = remote_args(_plan(ass_text=None))
    assert "{input1}" not in " ".join(args)
    assert "{fonts}" not in " ".join(args)
    assert args[-1] == "{output}"
