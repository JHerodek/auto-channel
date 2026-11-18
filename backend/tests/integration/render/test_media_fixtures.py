from pathlib import Path

import pytest
from tests.fixtures.media import CLIP_SECONDS

from autochannel.render.ffmpeg.run import ffprobe_json

# Duração esperada do VFR: 45 quadros a 30 fps (1,5 s) e o resto (45 quadros) a 24 fps (1,875 s).
VFR_EXPECTED_S = 45 / 30 + 45 / 24


async def _duration(path: Path) -> float:
    data = await ffprobe_json(path)
    return float(data["format"]["duration"])


@pytest.mark.parametrize(
    ("fixture_name", "expected_s"),
    [("clip_video_3s", CLIP_SECONDS), ("clip_video_vfr", VFR_EXPECTED_S), ("tone_1s", 1.0)],
)
async def test_media_fixtures_have_the_documented_duration(
    request: pytest.FixtureRequest, fixture_name: str, expected_s: float
) -> None:
    path: Path = request.getfixturevalue(fixture_name)

    assert abs(await _duration(path) - expected_s) <= 0.05


async def test_image_fixture_is_a_jpeg(request: pytest.FixtureRequest) -> None:
    path: Path = request.getfixturevalue("clip_image")

    data = await ffprobe_json(path)

    stream = data["streams"][0]
    assert stream["codec_name"] == "mjpeg"
    assert (int(stream["width"]), int(stream["height"])) == (800, 600)
