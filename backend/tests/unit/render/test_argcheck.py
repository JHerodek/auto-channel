from pathlib import Path

import pytest

from autochannel.render.ffmpeg.argcheck import (
    ArgumentRefusedError,
    fill_placeholders,
    validate_ffmpeg_args,
)

OK_SUBTITLED = [
    "-y", "-hide_banner", "-loglevel", "error", "-i", "{input0}",
    "-vf", "scale=1280:720,ass={input1}:fontsdir={fonts}", "-an", "-c:v", "libx264", "{output}",
]  # fmt: skip
OK_PLAIN = ["-y", "-i", "{input0}", "-vf", "scale=1280:720", "{output}"]
NAMES = ["input0", "input1"]


def test_accepts_subtitled_and_plain_segments() -> None:
    validate_ffmpeg_args(OK_SUBTITLED, NAMES)
    validate_ffmpeg_args(OK_PLAIN, ["input0"])


@pytest.mark.parametrize(
    "args",
    [
        ["-i", "http://evil/x", "{output}"],
        ["-i", "pipe:1", "{output}"],
        ["-f", "lavfi", "-i", "{input0}", "{output}"],
        ["-i", "{input0}", "-vf", "movie=/etc/passwd", "{output}"],
        ["-i", "{input0}", "-vf", "ass=/work/x.ass", "{output}"],
        ["-/vf", "x.txt", "-i", "{input0}", "{output}"],
        ["-i", "{input0}", "{output}", "-an", "{output}"],
        ["-i", "{input9}", "{output}"],
        ["-i", "{input0}", "-vf", "scale=1:1,{input7}", "{output}"],
        ["-i", "{input0}", "-filter_complex_script", "x", "{output}"],
        ["-i", "{input0}", "-vf", "sendcmd=f=x", "{output}"],
        ["-i", "{input0}", "-vf", "ass={input1}:fontsdir=/opt/fonts", "{output}"],
    ],
)
def test_refuses_unsafe_arguments(args: list[str]) -> None:
    with pytest.raises(ArgumentRefusedError):
        validate_ffmpeg_args(args, NAMES)


def test_fill_placeholders_uses_raw_paths_for_input_and_output() -> None:
    paths = {"input0": Path("/work/a.mp4"), "output": Path("/work/o.mp4")}
    filled = fill_placeholders(OK_PLAIN, paths)
    assert filled[filled.index("-i") + 1] == str(Path("/work/a.mp4"))
    assert filled[-1] == str(Path("/work/o.mp4"))


def test_fill_placeholders_escapes_windows_path_inside_filter() -> None:
    paths = {
        "input0": Path("a.mp4"),
        "input1": Path(r"C:\x\a.ass"),
        "fonts": Path(r"C:\f"),
        "output": Path("o.mp4"),
    }
    filled = fill_placeholders(OK_SUBTITLED, paths)
    vf = filled[filled.index("-vf") + 1]
    assert "ass=C\\\\:/x/a.ass" in vf
    assert "fontsdir=C\\\\:/f" in vf
