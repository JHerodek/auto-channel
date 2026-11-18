"""Piper (local, offline): executa o binário em subprocess; não fornece tempos por palavra."""

import asyncio
import uuid
import wave
from pathlib import Path

from autochannel.providers.llm.errors import ProviderUnavailableError
from autochannel.providers.tts.port import TTSResult, VoiceNotInstalledError


class PiperProvider:
    name = "piper"
    supports_word_timings = False

    def __init__(self, models_dir: Path, piper_bin: str | list[str] = "piper") -> None:
        self._models_dir = models_dir
        self._bin = [piper_bin] if isinstance(piper_bin, str) else list(piper_bin)

    async def synthesize(
        self,
        text: str,
        *,
        voice_id: str,
        rate: float = 1.0,
        pitch: float = 0.0,
        out_dir: Path,
    ) -> TTSResult:
        model = self._models_dir / f"{voice_id}.onnx"
        if not model.is_file():
            raise VoiceNotInstalledError(voice_id)
        await asyncio.to_thread(out_dir.mkdir, parents=True, exist_ok=True)
        path = out_dir / f"{uuid.uuid4().hex}.wav"
        # length_scale > 1 fala mais devagar: é o inverso da velocidade.
        args = [
            *self._bin,
            "--model",
            str(model),
            "--output_file",
            str(path),
            "--length_scale",
            f"{1.0 / rate:.3f}",
        ]
        try:
            proc = await asyncio.create_subprocess_exec(
                *args,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await proc.communicate(text.encode("utf-8"))
        except OSError as exc:
            raise ProviderUnavailableError(f"piper: {exc}") from exc
        if proc.returncode != 0 or not path.is_file():
            path.unlink(missing_ok=True)
            detail = stderr.decode("utf-8", errors="replace")[:200]
            raise ProviderUnavailableError(f"piper exited with {proc.returncode}: {detail}")
        # A saída é WAV PCM: o cabeçalho dá a duração exata, sem precisar do ffprobe.
        with wave.open(str(path), "rb") as wav:
            duration_s = wav.getnframes() / wav.getframerate()
        return TTSResult(
            audio_path=path,
            mime="audio/wav",
            duration_s=duration_s,
            word_timings=None,
            characters=len(text),
        )
