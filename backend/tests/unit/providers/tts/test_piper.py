import sys
from pathlib import Path

import pytest

from autochannel.providers.llm.errors import ProviderUnavailableError
from autochannel.providers.tts.piper import PiperProvider
from autochannel.providers.tts.port import VoiceNotInstalledError

# Executável falso: lê o texto do stdin e escreve um WAV de 0,5 s em --output_file.
FAKE_PIPER = """
import sys, wave
args = sys.argv[1:]
out = args[args.index("--output_file") + 1]
sys.stdin.read()
with wave.open(out, "wb") as w:
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(22050)
    w.writeframes(b"\\x00\\x00" * 11025)
"""


def _models(tmp_path: Path) -> Path:
    models = tmp_path / "models"
    models.mkdir()
    (models / "pt_BR-faber-medium.onnx").write_bytes(b"model")
    return models


def _fake_bin(tmp_path: Path, source: str) -> list[str]:
    script = tmp_path / "fake_piper.py"
    script.write_text(source, encoding="utf-8")
    return [sys.executable, str(script)]


async def test_synthesizes_wav_without_word_timings(tmp_path: Path) -> None:
    provider = PiperProvider(_models(tmp_path), _fake_bin(tmp_path, FAKE_PIPER))

    result = await provider.synthesize(
        "Olá", voice_id="pt_BR-faber-medium", out_dir=tmp_path / "out"
    )

    assert provider.supports_word_timings is False
    assert result.word_timings is None
    assert result.duration_s == pytest.approx(0.5)
    assert result.mime == "audio/wav"
    assert result.audio_path.is_file()


async def test_missing_voice_raises_voice_not_installed(tmp_path: Path) -> None:
    provider = PiperProvider(_models(tmp_path), _fake_bin(tmp_path, FAKE_PIPER))

    with pytest.raises(VoiceNotInstalledError) as caught:
        await provider.synthesize("Olá", voice_id="pt_BR-outra", out_dir=tmp_path)

    assert "Configurações, Sistema" in caught.value.hint


async def test_nonzero_exit_becomes_provider_unavailable(tmp_path: Path) -> None:
    provider = PiperProvider(_models(tmp_path), _fake_bin(tmp_path, "import sys\nsys.exit(3)\n"))

    with pytest.raises(ProviderUnavailableError):
        await provider.synthesize("Olá", voice_id="pt_BR-faber-medium", out_dir=tmp_path)


async def test_missing_binary_becomes_provider_unavailable(tmp_path: Path) -> None:
    provider = PiperProvider(_models(tmp_path), str(tmp_path / "no-such-piper"))

    with pytest.raises(ProviderUnavailableError):
        await provider.synthesize("Olá", voice_id="pt_BR-faber-medium", out_dir=tmp_path)
