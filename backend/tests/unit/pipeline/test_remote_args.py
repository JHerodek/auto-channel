"""Argumentos remotos do segmento (F6-T01b, passo 3a): só placeholders, nunca caminho do disco."""

import uuid
from pathlib import Path

from autochannel.pipeline.render_segments import SegmentPlan, remote_args
from autochannel.render.overlays import OverlayCue
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec

PROFILE = RenderProfile(width=1280, height=720, fps=30)


def _plan(*, ass_text: str | None) -> SegmentPlan:
    spec = SceneSpec(
        clip_sha256="a" * 64,
        clip_path=Path("/srv/secreto/clip.mp4"),
        in_s=0.0,
        motion="fit",
        frame_count=90,
        fps=30,
        clip_duration_s=5.0,
        overlays=(OverlayCue(0.0, 2.0, "TITULO", "title"),) if ass_text else (),
    )
    return SegmentPlan(
        render_id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        scene_id=uuid.uuid4(),
        position=0,
        spec=spec,
        profile=PROFILE,
        vertical_mode=None,
        digest="d" * 64,
        clip_path=Path("/srv/secreto/clip.mp4"),
        ass_text=ass_text,
    )


def test_scene_with_captions_uses_placeholders_only() -> None:
    args = remote_args(_plan(ass_text="[Script Info]\n"))
    assert args[args.index("-i") + 1] == "{input0}"
    vf = args[args.index("-vf") + 1]
    assert vf.endswith(",ass={input1}:fontsdir={fonts}")
    assert args[-1] == "{output}"
    assert "/srv/secreto" not in " ".join(args)


def test_scene_without_captions_has_no_subtitle_inputs() -> None:
    args = remote_args(_plan(ass_text=None))
    assert "{input1}" not in " ".join(args)
    assert "{fonts}" not in " ".join(args)
    assert args[-1] == "{output}"
