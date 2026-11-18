import asyncio
import uuid
import wave
from pathlib import Path
from typing import Any

import pytest

from autochannel.domain.errors import DomainError
from autochannel.providers.align.fake import FakeAlignmentProvider
from autochannel.providers.align.whisper import WhisperAligner
from autochannel.providers.registry import ProviderRegistry
from autochannel.settings.resolver import ResolvedSettings


class _VoiceSettings:
    def __init__(self, values: dict[str, Any]) -> None:
        self._values = values

    async def resolve_for(
        self, namespace: str, project_id: uuid.UUID | None = None, **_: Any
    ) -> ResolvedSettings:
        assert namespace == "voice"
        return ResolvedSettings(values=self._values)


class _NoCredentials:
    async def list_for(self, scope: Any) -> list[Any]:
        return []


def _registry(values: dict[str, Any], *, allow_fake: bool) -> ProviderRegistry:
    return ProviderRegistry(
        _NoCredentials(),  # type: ignore[arg-type]
        _VoiceSettings(values),  # type: ignore[arg-type]
        allow_fake=allow_fake,
        whisper_models_dir=Path("models-test"),
    )


async def test_aligner_defaults_to_whisper() -> None:
    aligner = await _registry({"aligner": "whisper"}, allow_fake=False).aligner(uuid.uuid4())
    assert isinstance(aligner, WhisperAligner)


async def test_aligner_fake_only_when_allowed() -> None:
    dev = await _registry({"aligner": "fake"}, allow_fake=True).aligner(uuid.uuid4())
    assert isinstance(dev, FakeAlignmentProvider)
    with pytest.raises(DomainError):
        await _registry({"aligner": "fake"}, allow_fake=False).aligner(uuid.uuid4())


def test_fake_aligner_spreads_words_over_wav_duration(tmp_path: Path) -> None:
    wav_path = tmp_path / "a.wav"
    with wave.open(str(wav_path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(b"\x00\x00" * 8000)  # 1 s

    result = asyncio.run(FakeAlignmentProvider().align(wav_path, "um dois", language="pt"))

    assert [t.word for t in result] == ["um", "dois"]
    assert (result[0].start_s, result[1].end_s) == (0.0, 1.0)
