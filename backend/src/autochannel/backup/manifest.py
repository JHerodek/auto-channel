"""Manifesto do backup e escolha dos arquivos que entram (F2-T08, passo 2). Funções puras."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from autochannel import __version__

FORMAT = 1
Scope = Literal["data", "full"]

# Arquivos que não se regeneram de graça. Segmentos e pôsteres ficam de fora no escopo "data".
DATA_KINDS = frozenset({"render", "thumbnail", "audio", "logo", "music", "font"})
DATA_RETENTIONS = frozenset({"permanent", "until_published"})


@dataclass(frozen=True)
class AssetRef:
    """Fatos de um asset necessários para o backup (sem depender do ORM)."""

    key: str
    kind: str
    retention: str
    sha256: str
    size_bytes: int


@dataclass(frozen=True)
class FileEntry:
    """Arquivo dentro do zip: caminho relativo, SHA-256 e tamanho."""

    path: str
    sha256: str
    size: int


def select_files(assets: Iterable[AssetRef], scope: Scope) -> list[AssetRef]:
    """`full` leva todo o storage; `data` leva só o que não se regenera (ver constantes)."""
    if scope == "full":
        return list(assets)
    if scope != "data":
        raise ValueError(f"escopo de backup desconhecido: {scope!r}")
    return [a for a in assets if a.kind in DATA_KINDS and a.retention in DATA_RETENTIONS]


def build_manifest(
    *,
    created_at: datetime,
    scope: Scope,
    db_sha256: str,
    files: list[FileEntry],
    app_version: str = __version__,
    alembic_revision: str | None = None,
    missing: list[str] | None = None,
) -> dict[str, Any]:
    """Monta o `manifest.json`. A KEK nunca entra no backup (`kek_included` é sempre falso)."""
    return {
        "format": FORMAT,
        "app_version": app_version,
        "alembic_revision": alembic_revision,
        "created_at": created_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "scope": scope,
        "db_sha256": db_sha256,
        "files": [{"path": f.path, "sha256": f.sha256, "size": f.size} for f in files],
        # Referências do banco sem arquivo (ou com chave inválida) na hora do backup.
        "missing": sorted(missing or []),
        "kek_included": False,
    }
