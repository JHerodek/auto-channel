"""Mídia de teste gerada com o FFmpeg fixado (nenhum binário de mídia fica versionado).

Cada fixture é gerada uma vez por sessão, em `tmp_path_factory`. Os nomes e durações são contratos:
os testes de render dependem deles. A geração é síncrona de propósito: roda no fixture, fora do
loop assíncrono do teste.
"""

import subprocess
from pathlib import Path

import pytest

from autochannel.render.ffmpeg.binaries import ffmpeg_path

CLIP_SECONDS = 3.0
VFR_SECONDS = 3.0


def _ffmpeg(*args: str) -> None:
    subprocess.run(  # noqa: S603 (argumentos fixos de teste; binário fixado no ffmpeg.lock)
        [str(ffmpeg_path()), "-hide_banner", "-loglevel", "error", "-y", *args],
        check=True,
        timeout=180,
        capture_output=True,
    )


@pytest.fixture(scope="session")
def media_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("media")


@pytest.fixture(scope="session")
def clip_video_3s(media_dir: Path) -> Path:
    """Vídeo de 3 s a 30 fps, com padrão que muda (testsrc2)."""
    path = media_dir / "clip_3s.mp4"
    _ffmpeg(
        "-f",
        "lavfi",
        "-i",
        f"testsrc2=size=640x360:rate=30:duration={CLIP_SECONDS}",
        "-pix_fmt",
        "yuv420p",
        str(path),
    )
    return path


@pytest.fixture(scope="session")
def clip_video_vfr(media_dir: Path) -> Path:
    """Vídeo de taxa variável: 45 quadros a 30 fps e depois o resto a 24 fps.

    É o caso que a normalização tem de corrigir: a taxa média não é um número limpo.
    """
    path = media_dir / "clip_vfr.mp4"
    timestamps = "setpts='if(lt(N,45),N/(30*TB),45/(30*TB)+(N-45)/(24*TB))'"
    _ffmpeg(
        "-f",
        "lavfi",
        "-i",
        f"testsrc2=size=640x360:rate=30:duration={VFR_SECONDS}",
        "-vf",
        timestamps,
        "-fps_mode",
        "vfr",
        "-pix_fmt",
        "yuv420p",
        str(path),
    )
    return path


@pytest.fixture(scope="session")
def clip_image(media_dir: Path) -> Path:
    """Imagem JPEG 800x600 para o movimento Ken Burns."""
    path = media_dir / "still.jpg"
    _ffmpeg("-f", "lavfi", "-i", "testsrc2=size=800x600:rate=1", "-frames:v", "1", str(path))
    return path


@pytest.fixture(scope="session")
def tone_1s(media_dir: Path) -> Path:
    """Tom senoidal de 1 s em WAV mono (áudio para os testes de mixagem)."""
    path = media_dir / "tone_1s.wav"
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-ac", "1", str(path))
    return path
