"""Encode de teste dos encoders de hardware e relatório do que a máquina usa (F2-T03)."""

from typing import Any

import pytest

from autochannel.render.errors import RenderError
from autochannel.render.ffmpeg.encoders import probe_encoder
from autochannel.render.ffmpeg.run import Completed
from autochannel.render.profile import (
    SUPPORTED_ENCODERS,
    parse_encoders,
    verify_hardware_encoders,
)

# Trecho real da saída de `ffmpeg -hide_banner -encoders` (cabeçalho e legenda incluídos).
ENCODERS_OUTPUT = """\
Encoders:
 V..... = Video
 A..... = Audio
 ------
 V....D libx264              libx264 H.264 / AVC (codec h264)
 V....D h264_nvenc           NVIDIA NVENC H.264 encoder (codec h264)
 V....D h264_qsv             H.264 / AVC (Intel Quick Sync Video acceleration) (codec h264)
 V....D h264_amf             AMD AMF H.264 Encoder (codec h264)
 A....D aac                  AAC (Advanced Audio Coding)
"""


class Recorder:
    """Runner falso: guarda os argumentos e falha para os encoders pedidos."""

    def __init__(self, failing: frozenset[str] = frozenset()) -> None:
        self.failing = failing
        self.calls: list[list[str]] = []

    async def __call__(self, args: list[str], **_: Any) -> Completed:
        self.calls.append(args)
        encoder = args[args.index("-c:v") + 1]
        if encoder in self.failing:
            raise RenderError("render.ffmpeg_failed", "saiu com código 1")
        return Completed(returncode=0, stdout=b"", stderr_tail="")


async def test_probe_encoder_is_true_when_the_test_encode_works() -> None:
    runner = Recorder()

    assert await probe_encoder("h264_nvenc", runner=runner) is True
    assert runner.calls[0][runner.calls[0].index("-c:v") + 1] == "h264_nvenc"


async def test_probe_encoder_is_false_when_the_executable_exits_with_1() -> None:
    assert await probe_encoder("h264_nvenc", runner=Recorder(frozenset({"h264_nvenc"}))) is False


async def test_probe_uses_a_short_synthetic_source_and_discards_the_output() -> None:
    runner = Recorder()

    await probe_encoder("h264_qsv", runner=runner)

    args = runner.calls[0]
    assert "lavfi" in args
    assert args[-2:] == ["null", "-"]
    assert "-frames:v" in args


def test_all_three_hardware_encoders_are_detected_in_the_real_output_format() -> None:
    listed = parse_encoders(ENCODERS_OUTPUT)

    assert {"libx264", "h264_nvenc", "h264_qsv", "h264_amf"} <= listed
    assert "aac" not in listed  # não é de vídeo
    assert "=" not in listed  # legenda do cabeçalho


async def test_listed_does_not_mean_usable() -> None:
    listed = parse_encoders(ENCODERS_OUTPUT)

    usable = await verify_hardware_encoders(
        listed, runner=Recorder(frozenset({"h264_nvenc", "h264_amf"}))
    )

    assert "h264_qsv" in usable
    assert "h264_nvenc" not in usable
    assert "h264_amf" not in usable
    assert "libx264" in usable  # software não precisa de teste


@pytest.mark.parametrize("encoder", sorted(SUPPORTED_ENCODERS))
def test_every_supported_encoder_is_a_known_name(encoder: str) -> None:
    assert encoder == "libx264" or encoder.startswith("h264_")
