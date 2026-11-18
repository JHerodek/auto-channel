"""Edge-TTS (serviço não oficial da Microsoft): MP3 com tempos nativos por palavra."""

import asyncio
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import edge_tts

from autochannel.providers.llm.errors import ProviderUnavailableError
from autochannel.providers.tts.port import TTSResult, WordTiming

_TICKS_PER_SECOND = 10_000_000  # offset e duration chegam em unidades de 100 ns

CommunicateFactory = Callable[..., Any]


def _percent(rate: float) -> str:
    return f"{round((rate - 1.0) * 100):+d}%"


def _hertz(pitch: float) -> str:
    return f"{round(pitch):+d}Hz"


class EdgeTTSProvider:
    name = "edge"
    supports_word_timings = True

    def __init__(self, communicate_factory: CommunicateFactory | None = None) -> None:
        self._factory = communicate_factory or edge_tts.Communicate

    async def synthesize(
        self,
        text: str,
        *,
        voice_id: str,
        rate: float = 1.0,
        pitch: float = 0.0,
        out_dir: Path,
    ) -> TTSResult:
        await asyncio.to_thread(out_dir.mkdir, parents=True, exist_ok=True)
        path = out_dir / f"{uuid.uuid4().hex}.mp3"
        timings: list[WordTiming] = []
        try:
            communicate = self._factory(
                text,
                voice_id,
                rate=_percent(rate),
                pitch=_hertz(pitch),
                boundary="WordBoundary",
            )
            with path.open("wb") as audio:
                async for chunk in communicate.stream():
                    if chunk["type"] == "audio":
                        audio.write(chunk["data"])
                    elif chunk["type"] == "WordBoundary":
                        start = chunk["offset"] / _TICKS_PER_SECOND
                        end = start + chunk["duration"] / _TICKS_PER_SECOND
                        timings.append(WordTiming(chunk["text"], start, end))
        except Exception as exc:  # serviço não oficial: qualquer falha de rede é transitória
            path.unlink(missing_ok=True)
            raise ProviderUnavailableError(f"edge-tts: {exc}") from exc
        # TODO(F1-T12): trocar pela duração do ffprobe; até lá, o fim da última palavra.
        duration_s = timings[-1].end_s if timings else 0.0
        return TTSResult(
            audio_path=path,
            mime="audio/mpeg",
            duration_s=duration_s,
            word_timings=timings,
            characters=len(text),
        )
