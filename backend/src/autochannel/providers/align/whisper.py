"""Adaptador `WhisperAligner`: faster-whisper (CPU, int8) transcreve e casa com o roteiro."""

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

from autochannel.providers.align.matching import match_words
from autochannel.providers.tts.port import WordTiming

DEFAULT_MODEL_SIZE = "small"


def whisper_language(language: str) -> str:
    """Código de idioma do Whisper: só o primário ('pt-BR' e 'pt_BR' viram 'pt')."""
    return language.replace("_", "-").split("-", 1)[0].lower()


class WhisperAligner:
    name = "whisper"

    def __init__(
        self,
        *,
        model_dir: Path,
        model_size: str = DEFAULT_MODEL_SIZE,
        compute_type: str = "int8",
        model_factory: Callable[[], Any] | None = None,
    ) -> None:
        self._model_dir = model_dir
        self._model_size = model_size
        self._compute_type = compute_type
        self._model_factory = model_factory or self._default_factory
        self._model: Any = None  # carregado sob demanda na primeira chamada

    def _default_factory(self) -> Any:
        from faster_whisper import WhisperModel  # import tardio: só o adaptador real precisa

        # A 1ª chamada baixa o modelo para `model_dir` (única rede; fora dos testes).
        return WhisperModel(
            self._model_size,
            device="cpu",
            compute_type=self._compute_type,
            download_root=str(self._model_dir),
        )

    def _ensure_model(self) -> Any:
        if self._model is None:
            self._model = self._model_factory()
        return self._model

    async def align(self, audio_path: Path, text: str, *, language: str) -> list[WordTiming]:
        return await asyncio.to_thread(self._align_sync, audio_path, text, language)

    def _align_sync(self, audio_path: Path, text: str, language: str) -> list[WordTiming]:
        model = self._ensure_model()
        segments, info = model.transcribe(
            str(audio_path),
            language=whisper_language(language),
            word_timestamps=True,
            vad_filter=False,
        )
        heard = [
            WordTiming(word=w.word, start_s=float(w.start), end_s=float(w.end))
            for segment in segments
            for w in (segment.words or [])
        ]
        total_s = float(getattr(info, "duration", 0.0) or 0.0)
        return match_words(text.split(), heard, total_s=total_s)
