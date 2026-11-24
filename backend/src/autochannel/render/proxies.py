"""Proxies 360p, miniaturas e forma de onda do editor (F3-T14): funções puras e comandos.

O proxy é para prévia rápida (não entra no render final). Cache por hash do asset fonte.
"""

import hashlib

PROXY_HEIGHT = 360
THUMB_HEIGHT = 90
THUMB_INTERVAL_S = 1
WAVE_SAMPLE_MS = 50
WAVE_MAX_BYTES = 200 * 1024
PROXY_TAG = "proxy360"


def derived_hash(asset_sha256: str, recipe: str) -> str:
    """Identidade de um derivado: o SHA do asset fonte mais a receita (ex.: `proxy360`)."""
    return hashlib.sha256(f"{asset_sha256}|{recipe}".encode()).hexdigest()


def proxy_hash(asset_sha256: str) -> str:
    """Identidade do proxy: o SHA do asset fonte mais a receita `proxy360`."""
    return derived_hash(asset_sha256, PROXY_TAG)


def build_proxy_command(source: str, output: str) -> list[str]:
    """Proxy 360p com GOP curto para `seek` rápido e sem áudio."""
    return [
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        source,
        "-vf",
        f"scale=-2:{PROXY_HEIGHT}",
        "-c:v",
        "libx264",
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


def waveform_from_samples(samples: list[int], sample_rate: int) -> dict[str, object]:
    """Picos normalizados 0-255 por janela de 50 ms, em JSON pequeno (≤ 200 KB)."""
    window = max(1, sample_rate * WAVE_SAMPLE_MS // 1000)
    peaks: list[int] = []
    for start in range(0, len(samples), window):
        block = samples[start : start + window]
        loudest = max((abs(value) for value in block), default=0)
        peaks.append(min(255, round(loudest * 255 / 32768)))
    while len(peaks) * 4 > WAVE_MAX_BYTES:  # decima se passar do limite
        peaks = peaks[::2]
    return {"sample_ms": WAVE_SAMPLE_MS, "peaks": peaks}
