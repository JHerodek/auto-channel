from pathlib import Path

import pytest

from autochannel.providers.stock.fake import FakeStockProvider
from autochannel.render.ffmpeg.mezzanine import build_mezzanine
from autochannel.render.ffmpeg.run import ffprobe_json


async def test_fake_clip_is_four_seconds_720p(tmp_path: Path) -> None:
    provider = FakeStockProvider()
    candidate = (await provider.search("sono", min_width=1280, orientation="landscape"))[0]
    clip = await provider.download(candidate, tmp_path / "clip.mp4")
    data = await ffprobe_json(clip)
    stream = next(s for s in data["streams"] if s["codec_type"] == "video")
    assert float(data["format"]["duration"]) == pytest.approx(4.0, abs=0.1)
    assert (stream["width"], stream["height"]) == (1280, 720)


async def test_mezzanine_cuts_scene_plus_margin(tmp_path: Path) -> None:
    provider = FakeStockProvider()
    candidate = (await provider.search("sono", min_width=1280, orientation="landscape"))[0]
    clip = await provider.download(candidate, tmp_path / "clip.mp4")
    out = await build_mezzanine(
        clip, tmp_path / "mezz.mp4", scene_seconds=1.0, width=1280, height=720
    )
    data = await ffprobe_json(out)
    stream = next(s for s in data["streams"] if s["codec_type"] == "video")
    assert float(data["format"]["duration"]) == pytest.approx(2.0, abs=0.1)
    assert stream["width"] == 1280
    assert not any(s["codec_type"] == "audio" for s in data["streams"])
