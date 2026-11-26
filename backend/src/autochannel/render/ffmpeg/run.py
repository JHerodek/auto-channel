"""Execução segura do FFmpeg e do ffprobe: lista de argumentos, nunca `shell=True`, com timeout."""

import asyncio
import contextlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from autochannel.render.errors import RenderError
from autochannel.render.ffmpeg.binaries import ffmpeg_path, ffprobe_path

STDERR_TAIL = 4096


@dataclass(frozen=True)
class Completed:
    returncode: int
    stdout: bytes
    stderr_tail: str


async def run(args: list[str], *, timeout_s: float, binary: Path | None = None) -> Completed:
    """Roda `binary` (padrão: ffmpeg) com `args`. Mata o processo se passar do `timeout_s`."""
    exe = binary or ffmpeg_path()
    try:
        process = await asyncio.create_subprocess_exec(
            str(exe),
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as error:
        raise RenderError(f"{exe.name} não executou: {error}") from error
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout_s)
    except TimeoutError as error:
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        raise RenderError(f"{exe.name} passou de {timeout_s:.0f} s e foi encerrado") from error
    except asyncio.CancelledError:
        # Cancelado (ex.: o agente recebeu `cancel` no heartbeat): não deixa o processo rodando.
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        raise
    tail = stderr.decode("utf-8", "replace")[-STDERR_TAIL:]
    return Completed(process.returncode or 0, stdout, tail)


async def run_checked(
    args: list[str], *, timeout_s: float, binary: Path | None = None
) -> Completed:
    done = await run(args, timeout_s=timeout_s, binary=binary)
    if done.returncode != 0:
        raise RenderError(
            f"{(binary or ffmpeg_path()).name} saiu com código {done.returncode}: "
            f"{done.stderr_tail[-300:]}"
        )
    return done


async def ffprobe_json(path: Path, *, timeout_s: float = 60) -> dict[str, Any]:
    """Metadados do arquivo: streams e formato, em JSON."""
    done = await run_checked(
        ["-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        timeout_s=timeout_s,
        binary=ffprobe_path(),
    )
    data: dict[str, Any] = json.loads(done.stdout.decode("utf-8"))
    return data
