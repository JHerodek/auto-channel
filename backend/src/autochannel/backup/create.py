"""Criação do `.zip` de backup (F2-T08, passo 3): banco + arquivos escolhidos + manifesto.

Só escreve em `backups/` e grava em fluxo (sem carregar arquivos grandes na memória). O destino
nunca vem do cliente.
"""

import hashlib
import json
import os
import re
import shutil
import sqlite3
import time
import uuid
import zipfile
from collections.abc import Callable, Iterable
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from autochannel.backup.manifest import AssetRef, FileEntry, Scope, build_manifest, select_files
from autochannel.backup.sqlite_copy import backup_sqlite_sync, readonly_uri
from autochannel.domain.errors import DomainError
from autochannel.storage.local import LocalStorage

BACKUP_PREFIX = "autochannel-"
BACKUP_SUFFIX = ".zip"
KEEP_BACKUPS = 5
CHUNK = 1024 * 1024
STORED_SUFFIXES = frozenset(
    {
        ".mp4",
        ".mov",
        ".mkv",
        ".webm",
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".mp3",
        ".m4a",
        ".ogg",
        ".flac",
    }
)
# Pasta de trabalho abandonada (processo morto no meio do backup) some depois deste tempo. Uma
# recente pode ser de outro backup em curso e não é tocada.
STALE_WORK_SECONDS = 3600


def _write_hashed(zf: zipfile.ZipFile, src: Path, arcname: str) -> FileEntry:
    """Copia `src` para dentro do zip em blocos, calculando SHA-256 e tamanho no caminho.

    Mídia já comprimida (mp4, jpg, mp3...) é guardada sem recompressão: gastaria CPU à toa.
    """
    digest = hashlib.sha256()
    size = 0
    info = zipfile.ZipInfo.from_file(src, arcname, strict_timestamps=False)
    info.compress_type = (
        zipfile.ZIP_STORED if src.suffix.lower() in STORED_SUFFIXES else zipfile.ZIP_DEFLATED
    )
    with src.open("rb") as reader, zf.open(info, "w", force_zip64=True) as writer:
        while chunk := reader.read(CHUNK):
            digest.update(chunk)
            writer.write(chunk)
            size += len(chunk)
    return FileEntry(path=arcname, sha256=digest.hexdigest(), size=size)


_SCOPE_IN_NAME = re.compile(r"-(data|full)\.zip$")


def _scope_of(path: Path) -> str:
    """Escopo gravado no nome (`autochannel-<data>-<escopo>.zip`); nome antigo vale `data`."""
    found = _SCOPE_IN_NAME.search(path.name)
    return found.group(1) if found else "data"


def clean_stale_work(backups_dir: Path, *, now: float | None = None) -> list[Path]:
    """Apaga `.work-*` abandonadas (cada uma tem uma cópia do banco). Devolve as apagadas."""
    current = time.time() if now is None else now
    removed: list[Path] = []
    for folder in backups_dir.glob(".work-*"):
        try:
            if folder.is_dir() and current - folder.stat().st_mtime > STALE_WORK_SECONDS:
                shutil.rmtree(folder, ignore_errors=True)
                removed.append(folder)
        except OSError:
            continue  # sumiu ou está em uso: fica para a próxima
    return removed


def prune_backups(backups_dir: Path, keep: int = KEEP_BACKUPS) -> list[Path]:
    """Mantém os `keep` backups mais recentes de cada escopo (o nome tem data e hora).

    A contagem é por escopo: vários backups `data` seguidos não apagam o único `full`.
    Também limpa pastas `.work-*` abandonadas. Devolve os backups apagados.
    """
    clean_stale_work(backups_dir)
    found = sorted(backups_dir.glob(f"{BACKUP_PREFIX}*{BACKUP_SUFFIX}"), reverse=True)
    removed: list[Path] = []
    kept_per_scope: dict[str, int] = {}
    for path in found:
        scope = _scope_of(path)
        kept_per_scope[scope] = kept_per_scope.get(scope, 0) + 1
        if kept_per_scope[scope] > keep:
            path.unlink(missing_ok=True)
            removed.append(path)
    return removed


def _alembic_revision(db: Path) -> str | None:
    """Revisão de migração gravada no banco (None se o banco não tem a tabela)."""
    try:
        with closing(sqlite3.connect(readonly_uri(db), uri=True)) as conn:
            row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
    except sqlite3.DatabaseError:
        return None
    return None if row is None else str(row[0])


def read_assets_sync(db: Path) -> list[AssetRef]:
    """Assets registrados na CÓPIA do banco (uma entrada por chave de armazenamento).

    Lê da cópia, não do banco vivo: assim o zip nunca referencia um asset criado depois do snapshot.
    """
    try:
        with closing(sqlite3.connect(readonly_uri(db), uri=True)) as conn:
            rows = conn.execute(
                "SELECT storage_key, kind, retention, sha256, size_bytes FROM assets"
            ).fetchall()
    except sqlite3.DatabaseError:
        return []  # banco sem a tabela (backup muito antigo ou de teste)
    return list({r[0]: AssetRef(r[0], r[1], r[2], r[3], r[4]) for r in rows}.values())


def _free_name(backups_dir: Path, now: datetime, scope: str) -> tuple[Path, datetime]:
    """Nome ainda livre: dois backups no mesmo segundo nunca sobrescrevem um ao outro."""
    stamp = now
    for _ in range(3600):
        candidate = backups_dir / f"{BACKUP_PREFIX}{stamp:%Y%m%d-%H%M%S}-{scope}{BACKUP_SUFFIX}"
        if not candidate.exists():
            return candidate, stamp
        stamp += timedelta(seconds=1)
    raise FileExistsError("sem nome livre para o backup")


def create_backup_sync(
    *,
    db_path: Path,
    storage_root: Path,
    backups_dir: Path,
    assets: Iterable[AssetRef] | Callable[[Path], Iterable[AssetRef]],
    scope: Scope,
    now: datetime,
    prune: bool = True,
) -> Path:
    """Gera o zip em `backups_dir` e devolve o caminho final. Falha não deixa resíduo.

    `assets` pode ser uma função que recebe a cópia do banco e devolve os assets (o job usa
    `read_assets_sync`, para a lista bater com o snapshot). `prune=False` não apaga backups
    antigos (a CLI do desinstalador usa uma pasta do usuário).
    """
    backups_dir.mkdir(parents=True, exist_ok=True)
    clean_stale_work(backups_dir)
    work = backups_dir / f".work-{uuid.uuid4().hex}"
    work.mkdir()
    try:
        db_copy = work / "autochannel.db"
        backup_sqlite_sync(db_path, db_copy)
        revision = _alembic_revision(db_copy)
        storage = LocalStorage(storage_root)
        refs = assets(db_copy) if callable(assets) else assets
        selected = select_files(refs, scope)

        out = work / "out.zip"
        files: list[FileEntry] = []
        missing: list[str] = []
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            db_entry = _write_hashed(zf, db_copy, "autochannel.db")
            for asset in selected:
                try:
                    src = storage.local_path(asset.key)
                except DomainError:  # chave inválida no banco: não derruba o backup inteiro
                    missing.append(asset.key)
                    continue
                if not src.is_file():
                    missing.append(asset.key)  # referência sem arquivo: fica registrada
                    continue
                files.append(_write_hashed(zf, src, f"storage/{asset.key}"))
            manifest: dict[str, Any] = build_manifest(
                created_at=now,
                scope=scope,
                db_sha256=db_entry.sha256,
                files=files,
                alembic_revision=revision,
                missing=missing,
            )
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))

        final, _ = _free_name(backups_dir, now, scope)
        os.replace(out, final)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if prune:
        prune_backups(backups_dir)
    return final
