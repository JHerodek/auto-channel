import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, ClassVar

import pytest

from autochannel.providers.llm.errors import ProviderUnavailableError
from autochannel.providers.tts.edge import EdgeTTSProvider
from autochannel.render.errors import RenderError


class FakeCommunicate:
    """Imita `edge_tts.Communicate`: nunca chama o serviço real."""

    calls: ClassVar[list[dict[str, Any]]] = []

    def __init__(self, text: str, voice: str, **kwargs: Any) -> None:
        FakeCommunicate.calls.append({"text": text, "voice": voice, **kwargs})

    async def stream(self) -> AsyncIterator[dict[str, Any]]:
        yield {"type": "audio", "data": b"ID3"}
        for i, word in enumerate(["um", "dois", "tres"]):
            yield {
                "type": "WordBoundary",
                "offset": i * 3_000_000,
                "duration": 3_000_000,
                "text": word,
            }
        yield {"type": "audio", "data": b"mp3"}


class FailingCommunicate:
    def __init__(self, text: str, voice: str, **kwargs: Any) -> None:
        pass

    async def stream(self) -> AsyncIterator[dict[str, Any]]:
        raise ConnectionError("offline")
        yield {}  # pragma: no cover


async def _probe_last_word(_path: Path) -> float:
    return 1.25


async def _probe_fails(_path: Path) -> float:
    raise RenderError("ffprobe indisponível")


async def test_collects_audio_and_word_timings(tmp_path: Path) -> None:
    FakeCommunicate.calls.clear()
    provider = EdgeTTSProvider(FakeCommunicate, _probe_last_word)

    result = await provider.synthesize(
        "um dois tres", voice_id="pt-BR-FranciscaNeural", rate=1.1, out_dir=tmp_path
    )

    assert result.audio_path.read_bytes() == b"ID3mp3"
    assert result.mime == "audio/mpeg"
    assert result.word_timings is not None
    assert [w.word for w in result.word_timings] == ["um", "dois", "tres"]
    assert result.word_timings[0].end_s == pytest.approx(0.3)
    assert result.word_timings[2].start_s == pytest.approx(0.6)
    assert result.duration_s == pytest.approx(
        1.25
    )  # a duração vem do ffprobe, não da última palavra
    assert result.characters == 12


async def test_duration_falls_back_to_last_word_when_probe_fails(tmp_path: Path) -> None:
    provider = EdgeTTSProvider(FakeCommunicate, _probe_fails)

    result = await provider.synthesize("um dois tres", voice_id="v", out_dir=tmp_path)

    assert result.duration_s == pytest.approx(0.9)


async def test_converts_rate_and_pitch_to_edge_format(tmp_path: Path) -> None:
    FakeCommunicate.calls.clear()

    await EdgeTTSProvider(FakeCommunicate, _probe_last_word).synthesize(
        "oi", voice_id="v", rate=1.1, pitch=-5, out_dir=tmp_path
    )
    await EdgeTTSProvider(FakeCommunicate, _probe_last_word).synthesize(
        "oi", voice_id="v", out_dir=tmp_path
    )

    assert FakeCommunicate.calls[0]["rate"] == "+10%"
    assert FakeCommunicate.calls[0]["pitch"] == "-5Hz"
    assert FakeCommunicate.calls[0]["boundary"] == "WordBoundary"
    assert FakeCommunicate.calls[1]["rate"] == "+0%"


async def test_network_failure_becomes_provider_unavailable(tmp_path: Path) -> None:
    provider = EdgeTTSProvider(FailingCommunicate)

    with pytest.raises(ProviderUnavailableError):
        await provider.synthesize("oi", voice_id="v", out_dir=tmp_path)

    assert await asyncio.to_thread(lambda: list(tmp_path.iterdir())) == []
