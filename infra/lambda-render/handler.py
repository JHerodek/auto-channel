"""Handler do Lambda de render (F6-T03a). Sem banco e sem credencial AWS: só URLs pré-assinadas.

Dependências (`downloader`, `uploader`, `runner`, `counter`) são injetáveis: os testes usam
versões falsas, e a imagem usa as reais, com FFmpeg de `/opt/ffmpeg`.
"""

import hashlib
import os
import shutil
import subprocess
import tempfile
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from argcheck import fill_placeholders, validate_ffmpeg_args
from contract import EventError, parse_event

MAX_OUTPUT_MB = int(os.environ.get("MAX_OUTPUT_MB", "200"))
MAX_INPUT_MB = 200
FFMPEG_TIMEOUT_S = 240
FFPROBE_TIMEOUT_S = 60


class RenderError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def http_get(url: str, dest: Path) -> None:
    with urllib.request.urlopen(url, timeout=60) as response, dest.open("wb") as writer:  # noqa: S310
        shutil.copyfileobj(response, writer)


def http_put(url: str, src: Path) -> None:
    request = urllib.request.Request(url, data=src.read_bytes(), method="PUT")  # noqa: S310
    request.add_header("Content-Type", "video/mp4")
    urllib.request.urlopen(request, timeout=120).close()  # noqa: S310


def run_ffmpeg(args: list[str]) -> None:
    binary = os.environ.get("FFMPEG_PATH", "/opt/ffmpeg/ffmpeg")
    done = subprocess.run(  # noqa: S603
        [binary, *args], capture_output=True, timeout=FFMPEG_TIMEOUT_S, check=False
    )
    if done.returncode != 0:
        tail = done.stderr.decode(errors="replace")[-300:]
        raise RenderError("render.ffmpeg_failed", f"FFmpeg saiu com código {done.returncode}: {tail}")


def count_frames(path: Path) -> int:
    binary = os.environ.get("FFPROBE_PATH", "/opt/ffmpeg/ffprobe")
    done = subprocess.run(  # noqa: S603
        [binary, "-v", "error", "-count_frames", "-select_streams", "v:0",
         "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, timeout=FFPROBE_TIMEOUT_S, check=False,
    )  # fmt: skip
    if done.returncode != 0 or not done.stdout.strip().isdigit():
        raise RenderError("render.ffprobe_failed", "não foi possível contar os quadros")
    return int(done.stdout.strip())


def handler(
    event: dict[str, Any],
    context: Any = None,
    *,
    downloader: Callable[[str, Path], None] = http_get,
    uploader: Callable[[str, Path], None] = http_put,
    runner: Callable[[list[str]], None] = run_ffmpeg,
    counter: Callable[[Path], int] = count_frames,
    now: Callable[[], float] = time.time,
) -> dict[str, Any]:
    started = now()
    try:
        ev = parse_event(event)
    except EventError as exc:
        return {"status": "error", "code": "render.invalid_event", "message": str(exc)}
    try:
        validate_ffmpeg_args(ev.args, [item.name for item in ev.inputs])
    except ValueError as exc:
        return {"status": "error", "code": "agent.args_refused", "message": str(exc)}

    workdir = Path(tempfile.mkdtemp(prefix="render-"))
    try:
        paths: dict[str, Path] = {}
        for item in ev.inputs:
            dest = workdir / f"{item.name}.bin"
            downloader(item.url, dest)
            if dest.stat().st_size > MAX_INPUT_MB * 1024 * 1024:
                raise RenderError("render.input_too_large", "insumo acima do limite")
            paths[item.name] = dest
        output = workdir / "output.mp4"
        paths["output"] = output
        paths["fonts"] = Path(os.environ.get("FONTS_DIR", "/opt/fonts"))
        runner(fill_placeholders(ev.args, paths))

        frames = counter(output)
        if frames != ev.expect.frame_count:
            raise RenderError("render.frame_mismatch", f"{frames} quadros, esperado {ev.expect.frame_count}")
        size = output.stat().st_size
        if size > MAX_OUTPUT_MB * 1024 * 1024:
            raise RenderError("render.output_too_large", "saída acima do limite")
        digest = hashlib.sha256(output.read_bytes()).hexdigest()
        uploader(ev.output.url, output)
        return {
            "status": "ok",
            "job_id": ev.job_id,
            "frame_count": frames,
            "sha256": digest,
            "size_bytes": size,
            "duration_ms": int((now() - started) * 1000),
        }
    except RenderError as exc:
        return {"status": "error", "job_id": ev.job_id, "code": exc.code, "message": str(exc)}
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
