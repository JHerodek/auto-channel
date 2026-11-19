"""Pastas, cache e FFmpeg no `--repair` (F2-T11, passo 5).

Nunca apaga nada em `storage/`: só o cache (`data/cache`, regenerável) é esvaziado.
"""

import shutil
import subprocess
from pathlib import Path

from autochannel.config import DataPaths, ensure_dirs
from autochannel.domain.errors import DomainError
from autochannel.render.ffmpeg.binaries import ffmpeg_path, ffprobe_path
from autochannel.repair.report import Status, StepResult

STEP_FOLDERS = "pastas"
STEP_CACHE = "cache"
STEP_FFMPEG = "FFmpeg"
FFMPEG_MISSING_MESSAGE = "FFmpeg ausente ou não executa; reinstale o programa pelo instalador"
VERSION_TIMEOUT_S = 20


def ensure_folders(paths: DataPaths) -> StepResult:
    """Recria as pastas que faltam (idempotente)."""
    expected = (paths.storage, paths.exports, paths.backups, paths.cache, paths.logs)
    missing = [folder.name for folder in expected if not folder.exists()]
    ensure_dirs(paths)
    if missing:
        return StepResult(STEP_FOLDERS, Status.FIXED, f"pastas recriadas: {', '.join(missing)}")
    return StepResult(STEP_FOLDERS, Status.OK, "pastas no lugar")


def clear_cache(cache_dir: Path, data_dir: Path) -> StepResult:
    """Esvazia `cache_dir` (regenerável). Recusa se a pasta for um link ou sair de `data_dir`."""
    if cache_dir.is_symlink() or not cache_dir.resolve().is_relative_to(data_dir.resolve()):
        return StepResult(
            STEP_CACHE,
            Status.ATTENTION,
            "a pasta de cache é um link ou está fora da pasta de dados; nada foi apagado",
        )
    removed = 0
    for entry in cache_dir.iterdir():
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        else:
            entry.unlink()
        removed += 1
    if removed:
        return StepResult(STEP_CACHE, Status.FIXED, f"cache limpo ({removed} item(ns))")
    return StepResult(STEP_CACHE, Status.OK, "cache já estava vazio")


def _runs_version(tool: Path) -> bool:
    try:
        done = subprocess.run(  # noqa: S603 - binário fixado do próprio app, sem shell
            [str(tool), "-version"],
            capture_output=True,
            timeout=VERSION_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def check_ffmpeg() -> StepResult:
    """Confere que `ffmpeg` e `ffprobe` existem e respondem a `-version`."""
    try:
        tools = [ffmpeg_path(), ffprobe_path()]
    except DomainError:
        return StepResult(STEP_FFMPEG, Status.ATTENTION, FFMPEG_MISSING_MESSAGE)
    if all(_runs_version(tool) for tool in tools):
        return StepResult(STEP_FFMPEG, Status.OK, "FFmpeg e FFprobe respondem")
    return StepResult(STEP_FFMPEG, Status.ATTENTION, FFMPEG_MISSING_MESSAGE)
