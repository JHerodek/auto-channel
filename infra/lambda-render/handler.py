"""Handler do render por segmento no Lambda (F6-T03a).

Regra fixa: nada de banco e nada de `boto3`. Só as URLs pré-assinadas do evento.
O callback assinado chega no F6-T03b (`# TODO(F6-T03b)` abaixo).
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from contract import ContractError, Event, parse_event
from validate import fill_placeholders, validate_ffmpeg_args

MB = 1024 * 1024
FFMPEG_PATH = os.environ.get("FFMPEG_PATH", "/opt/ffmpeg/ffmpeg")
FFPROBE_PATH = os.environ.get("FFPROBE_PATH", "/opt/ffmpeg/ffprobe")
FONTS_DIR = os.environ.get("FONTS_DIR", "/opt/fonts")
# /tmp é o diretório gravável do Lambda, reaproveitado entre invocações.
TMP_DIR = os.environ.get("TMPDIR", "/tmp")  # noqa: S108
MAX_INPUT_BYTES = 200 * MB
MAX_OUTPUT_BYTES = 200 * MB  # MAX_OUTPUT_MB=200 (ficha)
FFMPEG_TIMEOUT_S = 840  # abaixo do teto de 15 min do Lambda
HTTP_TIMEOUT_S = 120
CHUNK = 1024 * 1024


class RenderError(Exception):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


Downloader = Callable[[str, Path, int], None]
Uploader = Callable[[Path, str], None]
Runner = Callable[[list[str]], None]
Probe = Callable[[Path], int]


ALLOWED_URL_SCHEMES = frozenset({"http", "https"})


def _check_url(url: str) -> None:
    """Só HTTP(S): `urllib` também abriria `file:` e `ftp:`, lendo o disco do Lambda."""
    if urllib.parse.urlsplit(url).scheme not in ALLOWED_URL_SCHEMES:
        raise RenderError("render.invalid_url", "a URL precisa ser http ou https")


def http_get(url: str, dest: Path, max_bytes: int) -> None:
    _check_url(url)
    written = 0
    with urllib.request.urlopen(url, timeout=HTTP_TIMEOUT_S) as response, dest.open("wb") as out:  # noqa: S310
        while chunk := response.read(CHUNK):
            written += len(chunk)
            if written > max_bytes:
                raise RenderError("render.input_too_large", "insumo acima do limite")
            out.write(chunk)


def http_put(src: Path, url: str) -> None:
    _check_url(url)
    request = urllib.request.Request(  # noqa: S310 (esquema validado por _check_url)
        url,
        data=src.read_bytes(),
        method="PUT",
        headers={"Content-Type": "video/mp4"},
    )
    with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_S):  # noqa: S310
        return


def run_ffmpeg(argv: list[str]) -> None:
    subprocess.run([FFMPEG_PATH, *argv], check=True, timeout=FFMPEG_TIMEOUT_S)  # noqa: S603


def count_frames(path: Path) -> int:
    result = subprocess.run(  # noqa: S603
        [
            FFPROBE_PATH,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-count_frames",
            "-show_entries",
            "stream=nb_read_frames",
            "-of",
            "csv=p=0",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return int(result.stdout.strip())


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def handler(
    event: dict[str, Any],
    context: Any = None,
    *,
    downloader: Downloader = http_get,
    uploader: Uploader = http_put,
    runner: Runner = run_ffmpeg,
    probe: Probe = count_frames,
    now: Callable[[], float] = time.time,
) -> dict[str, Any]:
    started = now()
    try:
        ev: Event = parse_event(event)
    except ContractError as error:
        raise RenderError("render.invalid_event", str(error)) from error
    validate_ffmpeg_args(ev.args, [i.name for i in ev.inputs])

    workdir = Path(tempfile.mkdtemp(dir=TMP_DIR))
    try:
        paths: dict[str, Path] = {}
        for item in ev.inputs:
            dest = workdir / item.name
            downloader(item.url, dest, MAX_INPUT_BYTES)
            paths[item.name] = dest
        output = workdir / "output.mp4"
        paths["output"] = output
        paths["fonts"] = Path(FONTS_DIR)

        runner(fill_placeholders(ev.args, paths))

        frames = probe(output)
        if ev.expect and ev.expect.frame_count is not None and frames != ev.expect.frame_count:
            raise RenderError(
                "render.frame_mismatch",
                f"esperado {ev.expect.frame_count} quadros, saiu {frames}",
            )
        size = output.stat().st_size
        if size > MAX_OUTPUT_BYTES:
            raise RenderError("render.output_too_large", f"{size} bytes acima do limite")
        digest = _sha256(output)
        uploader(output, ev.output.url)
        # TODO(F6-T03b): enviar o callback assinado (HMAC) com este resultado.
        return {
            "status": "ok",
            "job_id": ev.job_id,
            "frame_count": frames,
            "sha256": digest,
            "size_bytes": size,
            "duration_ms": int((now() - started) * 1000),
        }
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
