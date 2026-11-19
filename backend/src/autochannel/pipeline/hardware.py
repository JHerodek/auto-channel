"""Detecção dos encoders de vídeo que a máquina usa de verdade (F2-T03).

O job `system.hardware` roda o encode de teste de cada encoder de hardware que o FFmpeg lista
(`render/ffmpeg/encoders.py`) e devolve o relatório no `result`. A API lê o último resultado
concluído em `GET /api/v1/system/hardware`. O job é da máquina, não de um canal (sem `project_id`).
"""

from typing import Any

from autochannel.jobs.registry import JobContext, job_handler
from autochannel.render.ffmpeg.binaries import ffmpeg_version
from autochannel.render.profile import available_encoders, clear_encoder_cache

# Ordem estável no relatório: o software primeiro, depois os de hardware.
SUPPORTED_ORDER = ["libx264", "h264_nvenc", "h264_qsv", "h264_amf"]


def hardware_report(available: frozenset[str]) -> dict[str, bool]:
    """Para cada encoder suportado, se a máquina o usa.

    `libx264` sempre consta como disponível: é o fallback do render (ADR-004) e roda em software.
    """
    report = {name: name in available for name in SUPPORTED_ORDER}
    report["libx264"] = True
    return report


@job_handler("system.hardware")
async def detect_hardware(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    clear_encoder_cache()  # a GPU pode ter mudado desde a última detecção
    available = await available_encoders()
    return {"encoders": hardware_report(available), "ffmpeg_version": ffmpeg_version()}
