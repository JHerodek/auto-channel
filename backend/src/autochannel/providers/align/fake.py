"""`FakeAlignmentProvider`: distribui as palavras uniformemente pela duração do WAV, sem rede."""

import asyncio
import wave
from pathlib import Path

from autochannel.providers.tts.port import WordTiming


class FakeAlignmentProvider:
    name = "fake"

    async def align(self, audio_path: Path, text: str, *, language: str) -> list[WordTiming]:
        duration_s = await asyncio.to_thread(_wav_duration, audio_path)
        words = text.split()
        if not words:
            return []
        step = duration_s / len(words)
        return [WordTiming(w, i * step, (i + 1) * step) for i, w in enumerate(words)]


def _wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as wav:
        return wav.getnframes() / wav.getframerate()
