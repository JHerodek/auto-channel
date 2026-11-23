"""Primeira execução (F2-T07): mede o encode da máquina e sugere o perfil de render.

`recommend_profile` é função pura. `run_encode_benchmark` roda o FFmpeg fixado e mede o tempo de
relógio. O job `system.benchmark` (capacidade `ffmpeg`) executa a medição fora da API.
"""

import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psutil

from autochannel.jobs.registry import JobContext, job_handler
from autochannel.render.ffmpeg.run import run_checked

BENCHMARK_JOB = "system.benchmark"
BENCH_SECONDS = 5
BENCH_TIMEOUT_S = 120
MAX_SLOTS = 2
HARDWARE_ORDER = ("h264_nvenc", "h264_qsv", "h264_amf")
REALTIME_SLOW = 0.8
REALTIME_OK = 2.0


@dataclass(frozen=True)
class BenchResult:
    realtime_factor: float  # segundos de vídeo codificados por segundo de relógio
    cpu_count: int
    ram_gb: float


def recommend_profile(b: BenchResult, hw_encoders: set[str]) -> dict[str, Any]:
    """Perfil de render sugerido. Nunca passa de `MAX_SLOTS` slots."""
    hardware = next((name for name in HARDWARE_ORDER if name in hw_encoders), "libx264")
    if b.realtime_factor < REALTIME_SLOW:
        return {"resolution": "720p", "preset": "ultrafast", "slots": 1, "encoder": "libx264"}
    if b.realtime_factor < REALTIME_OK:
        return {"resolution": "720p", "preset": "veryfast", "slots": 1, "encoder": hardware}
    if b.ram_gb >= 12 and b.cpu_count >= 8:
        return {
            "resolution": "1080p",
            "preset": "veryfast",
            "slots": min(2, MAX_SLOTS),
            "encoder": "libx264",
        }
    return {"resolution": "720p", "preset": "veryfast", "slots": 1, "encoder": hardware}


async def run_encode_benchmark(work_dir: Path, seconds: int = BENCH_SECONDS) -> float:
    """Codifica `seconds` de `testsrc2` 720p com o perfil padrão e devolve o fator tempo real."""
    target = work_dir / "bench.mp4"
    args = [
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"testsrc2=size=1280x720:rate=30:duration={seconds}",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "23",
        "-pix_fmt",
        "yuv420p",
        str(target),
    ]
    started = time.perf_counter()
    await run_checked(args, timeout_s=BENCH_TIMEOUT_S)
    elapsed = time.perf_counter() - started
    return seconds / elapsed


def hardware_info() -> tuple[int, float]:
    """Núcleos lógicos e RAM total em GB."""
    return os.cpu_count() or 1, round(psutil.virtual_memory().total / 1024**3, 1)


@job_handler(BENCHMARK_JOB)
async def run_benchmark(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        factor = await run_encode_benchmark(Path(tmp))
    cpu_count, ram_gb = hardware_info()
    return {"realtime_factor": round(factor, 3), "cpu_count": cpu_count, "ram_gb": ram_gb}
