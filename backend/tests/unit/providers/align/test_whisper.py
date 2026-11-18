import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from autochannel.providers.align.whisper import WhisperAligner


@dataclass
class _Word:
    word: str
    start: float
    end: float


@dataclass
class _Segment:
    words: list[_Word]


@dataclass
class _Info:
    duration: float


class _FakeModel:
    """Imita WhisperModel.transcribe sem baixar modelo nenhum."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def transcribe(self, audio: str, **kwargs: Any) -> tuple[list[_Segment], _Info]:
        self.calls.append({"audio": audio, **kwargs})
        words = [_Word("Olá", 0.0, 0.4), _Word("tudo", 0.4, 0.7), _Word("bem", 0.7, 1.0)]
        return [_Segment(words=words)], _Info(duration=1.5)


def test_whisper_aligner_returns_one_timing_per_script_word(tmp_path: Path) -> None:
    model = _FakeModel()
    aligner = WhisperAligner(model_dir=tmp_path, model_factory=lambda: model)

    result = asyncio.run(aligner.align(tmp_path / "a.wav", "Olá tudo bem com você", language="pt"))

    assert [t.word for t in result] == ["Olá", "tudo", "bem", "com", "você"]
    assert result[0].start_s == 0.0
    assert result[4].end_s == 1.5  # sem par: interpolado até a duração do áudio
    call = model.calls[0]
    assert call["word_timestamps"] is True
    assert call["language"] == "pt"


def test_model_is_loaded_once(tmp_path: Path) -> None:
    created: list[_FakeModel] = []

    def factory() -> _FakeModel:
        created.append(_FakeModel())
        return created[-1]

    aligner = WhisperAligner(model_dir=tmp_path, model_factory=factory)
    asyncio.run(aligner.align(tmp_path / "a.wav", "Olá", language="pt"))
    asyncio.run(aligner.align(tmp_path / "a.wav", "Olá", language="pt"))

    assert len(created) == 1


def test_regional_language_code_is_reduced_to_the_whisper_code(tmp_path: Path) -> None:
    model = _FakeModel()
    aligner = WhisperAligner(model_dir=tmp_path, model_factory=lambda: model)

    asyncio.run(aligner.align(tmp_path / "a.wav", "Olá", language="pt-BR"))

    assert model.calls[0]["language"] == "pt"  # 'pt-BR' não é um código válido do Whisper
