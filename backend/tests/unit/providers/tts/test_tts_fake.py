import wave
from pathlib import Path

import pytest

from autochannel.providers.tts.fake import FakeTTSProvider


async def test_short_text_has_minimum_duration_and_uniform_timings(tmp_path: Path) -> None:
    result = await FakeTTSProvider().synthesize("Olá mundo", voice_id="x", out_dir=tmp_path)

    assert result.duration_s == pytest.approx(0.6)
    assert result.characters == 9
    assert result.mime == "audio/wav"
    assert result.word_timings is not None
    assert [w.word for w in result.word_timings] == ["Olá", "mundo"]
    assert result.word_timings[0].start_s == 0
    assert result.word_timings[-1].end_s == pytest.approx(result.duration_s)


async def test_writes_a_valid_wav_with_the_reported_duration(tmp_path: Path) -> None:
    result = await FakeTTSProvider().synthesize("a" * 150, voice_id="x", out_dir=tmp_path)

    with wave.open(str(result.audio_path), "rb") as wav:
        assert wav.getframerate() == 24_000
        assert wav.getnframes() / wav.getframerate() == pytest.approx(10.0)
    assert result.audio_path.parent == tmp_path


async def test_without_timings_imitates_piper(tmp_path: Path) -> None:
    provider = FakeTTSProvider(with_timings=False)

    result = await provider.synthesize("Olá mundo", voice_id="x", out_dir=tmp_path)

    assert provider.supports_word_timings is False
    assert result.word_timings is None
