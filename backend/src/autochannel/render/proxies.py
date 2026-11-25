"""Proxies 360p, miniaturas e forma de onda do editor (F3-T14): funções puras e comandos.

O proxy é para prévia rápida (não entra no render final). Cache por hash do asset fonte.
"""

import array
import hashlib
import math
import sys
from collections.abc import Sequence

PROXY_HEIGHT = 360
THUMB_HEIGHT = 90
THUMB_INTERVAL_S = 1
WAVE_SAMPLE_MS = 50
WAVE_MAX_BYTES = 200 * 1024
PROXY_TAG = "proxy360"
# JPEG não passa de 65535 px por lado: a tira de miniaturas fica abaixo disso
SPRITE_MAX_WIDTH = 65_000
SPRITE_RECIPE = f"sprite{THUMB_HEIGHT}:v2"  # v2: tira limitada e ordem numérica
WAVE_RECIPE = "waveform:v2"  # v2: decimação por máximo, com `sample_ms` atualizado


def derived_hash(asset_sha256: str, recipe: str) -> str:
    """Identidade de um derivado: o SHA do asset fonte mais a receita (ex.: `proxy360`)."""
    return hashlib.sha256(f"{asset_sha256}|{recipe}".encode()).hexdigest()


def proxy_hash(asset_sha256: str, fps: int = 30) -> str:
    """Identidade do proxy: o SHA do asset fonte mais a receita (360p, yuv420p, fps do perfil)."""
    return derived_hash(asset_sha256, f"{PROXY_TAG}:yuv420p:{fps}fps")


def build_proxy_command(source: str, output: str, fps: int = 30) -> list[str]:
    """Proxy 360p com GOP curto para `seek` rápido e sem áudio.

    Sempre 8 bits 4:2:0 (`yuv420p`, perfil `high`): uma fonte 10 bits ou 4:4:4 geraria um H.264
    que o Chromium do editor não decodifica. O fps é o do perfil, o mesmo da grade da timeline,
    para a prévia andar quadro a quadro com o documento.
    """
    return [
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        source,
        "-vf",
        f"fps={fps},scale=-2:{PROXY_HEIGHT},format=yuv420p",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-profile:v",
        "high",
        "-preset",
        "veryfast",
        "-crf",
        "28",
        "-g",
        "15",
        "-an",
        "-movflags",
        "+faststart",
        output,
    ]


def build_thumbnails_command(source: str, pattern: str) -> list[str]:
    """Uma miniatura JPEG por intervalo (`pattern` tipo `thumb_%03d.jpg`)."""
    return [
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        source,
        "-vf",
        f"fps=1/{THUMB_INTERVAL_S},scale=-2:{THUMB_HEIGHT}",
        "-q:v",
        "5",
        pattern,
    ]


def sprite_selection(count: int, thumb_width: int) -> int:
    """Passo entre miniaturas (1 = todas) para a tira caber em `SPRITE_MAX_WIDTH` px."""
    if count <= 0 or thumb_width <= 0:
        return 1
    fits = max(1, SPRITE_MAX_WIDTH // thumb_width)
    return max(1, math.ceil(count / fits))


def thumb_number(name: str) -> int:
    """Número da miniatura em `thumb_<n>.jpg` (ordem numérica, não lexicográfica)."""
    return int(name.rsplit(".", 1)[0].rsplit("_", 1)[1])


class WaveformBuilder:
    """Picos por janela de 50 ms de PCM s16le mono, alimentado em blocos (memória constante)."""

    def __init__(self, sample_rate: int) -> None:
        self.window = max(1, sample_rate * WAVE_SAMPLE_MS // 1000)
        self.peaks: list[int] = []
        self._loudest = 0
        self._filled = 0
        self._leftover = b""

    def feed(self, chunk: bytes) -> None:
        data = self._leftover + chunk
        usable = len(data) - len(data) % 2
        self._leftover = data[usable:]
        view = array.array("h", data[:usable])
        if sys.byteorder == "big":  # o PCM é s16le
            view.byteswap()
        index = 0
        total = len(view)
        while index < total:
            take = min(self.window - self._filled, total - index)
            block = view[index : index + take]
            loudest = max(max(block), -min(block))
            self._loudest = max(self._loudest, loudest)
            self._filled += take
            index += take
            if self._filled == self.window:
                self._close_window()

    def _close_window(self) -> None:
        self.peaks.append(min(255, round(self._loudest * 255 / 32768)))
        self._loudest = 0
        self._filled = 0

    def result(self) -> dict[str, object]:
        if self._filled:
            self._close_window()
        return decimate(self.peaks, WAVE_SAMPLE_MS)


def decimate(peaks: Sequence[int], sample_ms: int) -> dict[str, object]:
    """Junta janelas vizinhas pelo máximo até caber em `WAVE_MAX_BYTES`, dobrando `sample_ms`:
    nenhum pico some (descartar uma janela sim, outra não perderia os picos curtos)."""
    out = list(peaks)
    while len(out) * 4 > WAVE_MAX_BYTES:
        out = [max(out[index : index + 2]) for index in range(0, len(out), 2)]
        sample_ms *= 2
    return {"sample_ms": sample_ms, "peaks": out}


def waveform_from_samples(samples: Sequence[int], sample_rate: int) -> dict[str, object]:
    """Picos normalizados 0-255 por janela de 50 ms, em JSON pequeno (≤ 200 KB)."""
    builder = WaveformBuilder(sample_rate)
    pcm = array.array("h", samples)
    if sys.byteorder == "big":
        pcm.byteswap()
    builder.feed(pcm.tobytes())
    return builder.result()
