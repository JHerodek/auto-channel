"""Localiza o FFmpeg fixado (ADR-015). A versão vem de `ffmpeg.lock` e entra no hash do render."""

import json
import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

from autochannel.domain.errors import DomainError

LOCK_NAME = "ffmpeg.lock"


def _repo_root() -> Path | None:
    """Sobe a partir deste arquivo até achar o `ffmpeg.lock` (raiz do repositório)."""
    for folder in Path(__file__).resolve().parents:
        if (folder / LOCK_NAME).is_file():
            return folder
    return None


def _missing(detail: str) -> DomainError:
    return DomainError(
        code="render.ffmpeg_missing",
        title="FFmpeg não encontrado",
        status=503,
        detail=f"{detail} Rode: python scripts/fetch-ffmpeg",
    )


def _executable_name(tool: str) -> str:
    return f"{tool}.exe" if os.name == "nt" else tool


def _bundled(tool: str) -> Path | None:
    """FFmpeg do pacote do desktop: `<resources>/ffmpeg/bin`, ao lado da pasta do backend.

    Só vale no executável congelado (PyInstaller), onde `sys.executable` é o próprio
    `autochannel-server` em `<resources>/backend/`.
    """
    if not getattr(sys, "frozen", False):
        return None
    candidate = Path(sys.executable).parent.parent / "ffmpeg" / "bin" / _executable_name(tool)
    return candidate if candidate.is_file() else None


def _locate(tool: str, env_var: str) -> Path:
    """Ordem de busca: variável de ambiente, FFmpeg do pacote, `tools/ffmpeg` do repositório."""
    override = os.environ.get(env_var)
    if override:
        path = Path(override)
        if path.is_file():
            return path
        raise _missing(f"{env_var} aponta para um arquivo que não existe.")
    bundled = _bundled(tool)
    if bundled is not None:
        return bundled
    root = _repo_root()
    if root is not None:
        candidate = root / "tools" / "ffmpeg" / "bin" / _executable_name(tool)
        if candidate.is_file():
            return candidate
    raise _missing(f"{tool} não está em tools/ffmpeg/bin.")


def ffmpeg_path() -> Path:
    return _locate("ffmpeg", "FFMPEG_PATH")


def ffprobe_path() -> Path:
    return _locate("ffprobe", "FFPROBE_PATH")


def _lock_path() -> Path | None:
    """`ffmpeg.lock` do pacote (PyInstaller) ou, no desenvolvimento, o da raiz do repositório."""
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle is not None and (Path(bundle) / LOCK_NAME).is_file():
        return Path(bundle) / LOCK_NAME
    root = _repo_root()
    return None if root is None else root / LOCK_NAME


@lru_cache(maxsize=1)
def ffmpeg_lock() -> dict[str, Any]:
    path = _lock_path()
    if path is None:
        raise _missing("ffmpeg.lock não foi encontrado.")
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def ffmpeg_version() -> str:
    """Versão fixada no lock (entra no `segment_hash` e no hash do perfil de render)."""
    return str(ffmpeg_lock()["version"])
