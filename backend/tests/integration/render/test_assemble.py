"""Montagem real com o FFmpeg fixado (F1-T19): duração de vídeo e áudio tem de bater."""

from pathlib import Path

import pytest

from autochannel.render.assemble import assemble, check_av_duration
from autochannel.render.errors import RenderError
from autochannel.render.ffmpeg.run import run_checked
from autochannel.render.ffmpeg.segment import count_frames

FPS = 30


async def _segment(path: Path, seconds: float, color: str) -> None:
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:size=320x180:rate={FPS}:duration={seconds}",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        timeout_s=120,
    )


async def _audio(path: Path, seconds: float) -> None:
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=r=48000:cl=stereo:d={seconds}",
            str(path),
        ],
        timeout_s=120,
    )


async def _three_segments(tmp_path: Path) -> list[Path]:
    segments = []
    for index, color in enumerate(["red", "green", "blue"]):
        path = tmp_path / f"seg-{index}.mp4"
        await _segment(path, 1.0, color)
        segments.append(path)
    return segments


async def test_assembled_file_has_video_and_audio_of_the_same_length(tmp_path: Path) -> None:
    segments = await _three_segments(tmp_path)
    audio = tmp_path / "master.flac"
    await _audio(audio, 3.0)
    output = tmp_path / "out.mp4"

    await assemble(segments, audio, output, tmp_path, fps=FPS)

    assert output.exists()
    assert await count_frames(output) == 3 * FPS


async def test_audio_half_a_second_longer_is_rejected_and_output_removed(tmp_path: Path) -> None:
    segments = await _three_segments(tmp_path)
    audio = tmp_path / "long.flac"
    await _audio(audio, 3.5)
    output = tmp_path / "drift.mp4"

    with pytest.raises(RenderError) as error:
        await assemble(segments, audio, output, tmp_path, fps=FPS)

    assert error.value.code == "render.av_drift"
    assert not output.exists()


async def test_check_accepts_output_with_matching_lengths(tmp_path: Path) -> None:
    segments = await _three_segments(tmp_path)
    audio = tmp_path / "exact.flac"
    await _audio(audio, 3.0)
    output = tmp_path / "ok.mp4"
    await assemble(segments, audio, output, tmp_path, fps=FPS)

    await check_av_duration(output, FPS)

    assert output.exists()
