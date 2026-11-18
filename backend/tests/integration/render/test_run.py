from pathlib import Path

import pytest

from autochannel.render.ffmpeg.binaries import ffmpeg_version
from autochannel.render.ffmpeg.run import ffprobe_json, run_checked


async def test_generated_tone_has_the_expected_duration(tmp_path: Path) -> None:
    out = tmp_path / "tone.wav"
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1",
            "-y",
            str(out),
        ],
        timeout_s=60,
    )
    data = await ffprobe_json(out)
    assert float(data["format"]["duration"]) == pytest.approx(1.0, abs=0.05)


async def test_binary_is_the_locked_version() -> None:
    done = await run_checked(["-version"], timeout_s=30)
    first_line = done.stdout.decode("utf-8", "replace").splitlines()[0]
    assert first_line.startswith(f"ffmpeg version n{ffmpeg_version()}")
