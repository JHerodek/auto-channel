"""Porta `TTSProvider`: voz de uma cena, com tempos por palavra quando o provedor os dá."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


class VoiceNotInstalledError(Exception):
    """A voz pedida não está instalada (Piper: o modelo `.onnx` não existe). Download: F2-T15."""

    def __init__(self, voice_id: str) -> None:
        super().__init__(f"voice not installed: {voice_id}")
        self.voice_id = voice_id


@dataclass(frozen=True)
class WordTiming:
    word: str
    start_s: float
    end_s: float


@dataclass(frozen=True)
class TTSResult:
    audio_path: Path  # arquivo temporário; quem chama move para o storage
    mime: str
    duration_s: float
    word_timings: list[WordTiming] | None  # None = o provedor não fornece (Piper)
    characters: int


class TTSProvider(Protocol):
    name: str
    supports_word_timings: bool

    async def synthesize(
        self,
        text: str,
        *,
        voice_id: str,
        rate: float = 1.0,
        pitch: float = 0.0,
        out_dir: Path,
    ) -> TTSResult: ...
