"""Lista de permitidos do validador de argumentos remotos (revisão de segurança da F6)."""

import itertools
from pathlib import Path
from typing import Literal

import pytest

from autochannel.render.ffmpeg.argcheck import ArgCheckError, validate_ffmpeg_args
from autochannel.render.ffmpeg.segment import build_segment_args
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec

NAMES = ["input0", "input1"]
BYPASSES = [
    ["-i", "{input0}", "-filter_complex", "'movie'=/etc/passwd[v]", "{output}"],
    ["-i", "{input0}", "-filter_complex", "mo\vie=/etc/passwd[v]", "{output}"],
    ["-i", "{input0}", "-vf", "drawtext='textfile=/etc/passwd'", "{output}"],
    ["-i", "{input0}", "-vf", "drawtext=textfile=/etc/passwd", "{output}"],
    ["-i", "{input0}", "-progress", "C:/x.txt", "{output}"],
    ["-i", "{input0}", "C:/Users/u/Documents/projeto.mp4", "{output}"],
    ["-i", "{input0}", "-vf", "scale=1:1:sws_flags=x", "-x", "y", "{output}"],
    ["-i", "{input0}", "-x264-params", "stats=/etc/x", "{output}"],
    ["-i", "{input0}", "-stats_enc_pre", "C:/x", "{output}"],
    ["-i", "{input0}", "-vf", "ass={input0}:fontsdir=/etc", "{output}"],
    ["-i", "{input0}", "-vf", "ass=/work/x.ass", "{output}"],
    ["-i", "{input0}", "-vf", "subtitles=/work/x.ass", "{output}"],
]


@pytest.mark.parametrize("args", BYPASSES)
def test_bypass_attempts_are_refused(args: list[str]) -> None:
    with pytest.raises(ArgCheckError):
        validate_ffmpeg_args(args, NAMES)


def test_every_argument_set_the_segment_builder_emits_is_accepted() -> None:
    """O conjunto permitido cobre o que o render remoto gera (fit, Ken Burns, vertical, legenda)."""
    motions: list[Literal["fit", "ken_burns"]] = ["fit", "ken_burns"]
    for motion, vertical, ass, fonts, (width, height), clip_len in itertools.product(
        motions,
        [None, "crop_center", "blur_bg"],
        [None, "{input1}"],
        [None, "{fonts}"],
        [(1280, 720), (720, 1280)],
        [2.0, 5.0],  # clipe curto (loop com -stream_loop) e clipe longo
    ):
        spec = SceneSpec(
            clip_sha256="a" * 64,
            clip_path=Path("{input0}"),
            in_s=0.0,
            motion=motion,
            frame_count=90,
            fps=30,
            clip_duration_s=clip_len,
        )
        profile = RenderProfile(width=width, height=height, fps=30, encoder="libx264")
        args = build_segment_args(
            spec, profile, "{output}", ass=ass, fonts_dir=fonts, vertical_mode=vertical
        )
        names = ["input0"] + (["input1"] if ass else [])
        validate_ffmpeg_args(args, names)
