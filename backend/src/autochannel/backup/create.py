"""Criação do `.zip` de backup (F2-T08, passo 3): banco + arquivos escolhidos + manifesto.

Só escreve em `backups/` e grava em fluxo (sem carregar arquivos grandes na memória). O destino
nunca vem do cliente.
"""

import hashlib
import json
import os
import shutil
import uuid
import zipfile
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

from autochannel.backup.manifest import AssetRef, FileEntry, Scope, build_manifest, select_files
from autochannel.backup.sqlite_copy import backup_sqlite_sync
from autochannel.storage.local import LocalStorage

BACKUP_PREFIX = "autochannel-"
BACKUP_SUFFIX = ".zip"
KEEP_BACKUPS = 5
CHUNK = 1024 * 1024


def _write_hashed(zf: zipfile.ZipFile, src: Path, arcname: str) -> FileEntry:
    """Copia `src` para dentro do zip em blocos, calculando SHA-256 e tamanho no caminho."""
    digest = hashlib.sha256()
    size = 0
    with src.open("rb") as reader, zf.open(arcname, "w", force_zip64=True) as writer:
        while chunk := reader.read(CHUNK):
            digest.update(chunk)
            writer.write(chunk)
            size += len(chunk)
    return FileEntry(path=arcname, sha256=digest.hexdigest(), size=size)


def prune_backups(backups_dir: Path, keep: int = KEEP_BACKUPS) -> list[Path]:
    """Mantém os `keep` backups mais recentes (o nome tem data e hora). Devolve os apagados."""
    found = sorted(backups_dir.glob(f"{BACKUP_PREFIX}*{BACKUP_SUFFIX}"), reverse=True)
    removed = found[keep:]
    for old in removed:
        old.unlink(missing_ok=True)
    return removed


def create_backup_sync(
    *,
    db_path: Path,
    storage_root: Path,
    backups_dir: Path,
    assets: Iterable[AssetRef],
    scope: Scope,
    now: datetime,
    prune: bool = True,
) -> Path:
    """Gera o zip em `backups_dir` e devolve o caminho final. Falha não deixa resíduo.

    `prune=False` não apaga backups antigos (a CLI do desinstalador usa uma pasta do usuário).
    """
    backups_dir.mkdir(parents=True, exist_ok=True)
    work = backups_dir / f".work-{uuid.uuid4().hex}"
    work.mkdir()
    try:
        db_copy = work / "autochannel.db"
        backup_sqlite_sync(db_path, db_copy)
        storage = LocalStorage(storage_root)
        selected = select_files(assets, scope)

        out = work / "out.zip"
        files: list[FileEntry] = []
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            db_entry = _write_hashed(zf, db_copy, "autochannel.db")
            for asset in selected:
                src = storage.local_path(asset.key)
                if not src.is_file():
                    continue  # referência sem arquivo: não entra e não aparece no manifesto
                files.append(_write_hashed(zf, src, f"storage/{asset.key}"))
            manifest: dict[str, Any] = build_manifest(
                created_at=now,
                scope=scope,
                db_sha256=db_entry.sha256,
                files=files,
            )
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))

        final = backups_dir / f"{BACKUP_PREFIX}{now:%Y%m%d-%H%M%S}{BACKUP_SUFFIX}"
        os.replace(out, final)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if prune:
        prune_backups(backups_dir)
    return final
