"""`FakeTTSProvider`: gera um WAV de silêncio, sem rede, para os testes e o perfil de dev."""

import asyncio
import uuid
import wave
from pathlib import Path

from autochannel.providers.tts.port import TTSResult, WordTiming

SAMPLE_RATE = 24_000
CHARS_PER_SECOND = 15


class FakeTTSProvider:
    name = "fake"

    def __init__(self, *, with_timings: bool = True) -> None:
        self.with_timings = with_timings  # False imita o Piper (sem tempos por palavra)
        self.supports_word_timings = with_timings

    async def synthesize(
        self,
        text: str,
        *,
        voice_id: str,
        rate: float = 1.0,
        pitch: float = 0.0,
        out_dir: Path,
    ) -> TTSResult:
        duration_s = max(0.5, len(text) / CHARS_PER_SECOND)
        await asyncio.to_thread(out_dir.mkdir, parents=True, exist_ok=True)
        path = out_dir / f"{uuid.uuid4().hex}.wav"
        with wave.open(str(path), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(SAMPLE_RATE)
            wav.writeframes(b"\x00\x00" * round(duration_s * SAMPLE_RATE))
        return TTSResult(
            audio_path=path,
            mime="audio/wav",
            duration_s=duration_s,
            word_timings=_spread(text, duration_s) if self.with_timings else None,
            characters=len(text),
        )


def _spread(text: str, duration_s: float) -> list[WordTiming]:
    words = text.split()
    if not words:
        return []
    step = duration_s / len(words)
    return [WordTiming(w, i * step, (i + 1) * step) for i, w in enumerate(words)]
