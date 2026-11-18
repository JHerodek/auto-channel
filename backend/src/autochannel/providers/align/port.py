"""Porta `AlignmentProvider`: tempos por palavra do roteiro sobre um áudio já gerado."""

from pathlib import Path
from typing import Protocol

from autochannel.providers.tts.port import WordTiming


class AlignmentProvider(Protocol):
    name: str

    async def align(self, audio_path: Path, text: str, *, language: str) -> list[WordTiming]: ...
