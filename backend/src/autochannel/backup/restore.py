"""Restauração segura de um backup (F2-T08, passo 4). Só com o backend parado.

Ordem: valida o manifesto e os nomes dentro do zip; extrai para uma pasta temporária confirmando
o SHA-256 de cada arquivo; confere o `integrity_check` do banco; só então troca a pasta de dados.
A pasta atual é guardada (não apagada). Qualquer falha antes da troca deixa os dados intactos.
"""

import hashlib
import json
import shutil
import sqlite3
import zipfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from autochannel.backup.manifest import FORMAT

DB_NAME = "autochannel.db"
MANIFEST_NAME = "manifest.json"
STORAGE_PREFIX = "storage/"
CHUNK = 1024 * 1024


class RestoreError(Exception):
    """Restauração recusada. Os dados atuais continuam como estavam."""


def _version_tuple(version: str) -> tuple[int, ...]:
    try:
        return tuple(int(part) for part in version.split("."))
    except ValueError as exc:
        raise RestoreError(f"versão do backup inválida: {version!r}") from exc


def _check_member_name(name: str) -> None:
    """Recusa caminho absoluto, `..`, barra invertida, drive e tudo fora do formato esperado."""
    if not name or "\\" in name or ":" in name or name.startswith("/"):
        raise RestoreError(f"entrada suspeita no backup: {name!r}")
    if any(part in ("..", "") for part in PurePosixPath(name).parts):
        raise RestoreError(f"entrada suspeita no backup: {name!r}")
    if name not in (MANIFEST_NAME, DB_NAME) and not name.startswith(STORAGE_PREFIX):
        raise RestoreError(f"entrada não esperada no backup: {name!r}")


def _read_manifest(zf: zipfile.ZipFile, current_version: str) -> dict[str, Any]:
    try:
        manifest: dict[str, Any] = json.loads(zf.read(MANIFEST_NAME))
    except (KeyError, ValueError) as exc:
        raise RestoreError("backup sem manifesto válido") from exc
    if manifest.get("format") != FORMAT:
        raise RestoreError("formato de backup não suportado")
    if _version_tuple(str(manifest.get("app_version", ""))) > _version_tuple(current_version):
        raise RestoreError("backup de versão mais nova que esta instalação")
    return manifest


def _expected_hashes(manifest: dict[str, Any]) -> dict[str, str]:
    expected = {DB_NAME: str(manifest["db_sha256"])}
    for entry in manifest["files"]:
        path = str(entry["path"])
        if not path.startswith(STORAGE_PREFIX):
            raise RestoreError(f"entrada de manifesto inesperada: {path!r}")
        expected[path] = str(entry["sha256"])
    return expected


def _extract_verified(zf: zipfile.ZipFile, name: str, target: Path, sha256: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    with zf.open(name) as reader, target.open("wb") as writer:
        while chunk := reader.read(CHUNK):
            digest.update(chunk)
            writer.write(chunk)
    if digest.hexdigest() != sha256:
        raise RestoreError(f"arquivo adulterado no backup: {name}")


def _check_integrity(db: Path) -> None:
    try:
        with closing(sqlite3.connect(db)) as conn:
            row = conn.execute("PRAGMA integrity_check").fetchone()
    except sqlite3.DatabaseError as exc:
        raise RestoreError("banco do backup está corrompido") from exc
    if row is None or row[0] != "ok":
        raise RestoreError("banco do backup está corrompido")


def _cancel_pending_jobs(db: Path, now: datetime) -> None:
    """Cancela jobs `queued`/`leased` do snapshot restaurado.

    O snapshot pode ter sido tirado com um backup em curso ou um upload no meio. Sem isso, o reaper
    devolveria esses jobs à fila e eles rodariam de novo sozinhos (backup repetido, publicação
    duplicada). Bancos sem a tabela `jobs` (testes, backups muito antigos) passam sem mudança.
    """
    error = json.dumps({"code": "backup.restored", "detail": "Cancelado pela restauração."})
    try:
        with closing(sqlite3.connect(db)) as conn:
            has_jobs = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'jobs'"
            ).fetchone()
            if has_jobs:
                conn.execute(
                    "UPDATE jobs SET status = 'cancelled', error = ?, finished_at = ?,"
                    " lease_owner = NULL, lease_expires_at = NULL"
                    " WHERE status IN ('queued', 'leased')",
                    (error, now.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S.%f")),
                )
                conn.commit()
    except sqlite3.DatabaseError as exc:
        raise RestoreError("não foi possível preparar os jobs do banco restaurado") from exc


def _swap(staged: Path, data_dir: Path, now: datetime) -> Path | None:
    """Troca a pasta de dados pela extraída. A anterior é mantida ao lado, nunca apagada."""
    kept: Path | None = None
    if data_dir.exists():
        kept = data_dir.with_name(f"{data_dir.name}.antes-da-restauracao-{now:%Y%m%d-%H%M%S}")
        data_dir.rename(kept)
    try:
        staged.rename(data_dir)
    except OSError:
        if kept is not None:
            kept.rename(data_dir)
        raise
    return kept


def restore_backup(
    zip_path: Path,
    data_dir: Path,
    *,
    current_version: str,
    now: datetime,
) -> Path | None:
    """Restaura `zip_path` em `data_dir`. Devolve a pasta anterior guardada (ou None)."""
    staged = data_dir.with_name(f"{data_dir.name}.restore-tmp")
    shutil.rmtree(staged, ignore_errors=True)
    try:
        try:
            zf_ctx = zipfile.ZipFile(zip_path)
        except zipfile.BadZipFile as exc:
            raise RestoreError("o arquivo não é um backup .zip válido") from exc
        with zf_ctx as zf:
            for name in zf.namelist():
                _check_member_name(name)
            manifest = _read_manifest(zf, current_version)
            expected = _expected_hashes(manifest)
            if set(zf.namelist()) != set(expected) | {MANIFEST_NAME}:
                raise RestoreError("conteúdo do zip não bate com o manifesto")
            staged.mkdir(parents=True)
            for name, sha256 in expected.items():
                target = staged / name
                if not target.resolve().is_relative_to(staged.resolve()):
                    raise RestoreError(f"entrada suspeita no backup: {name!r}")
                _extract_verified(zf, name, target, sha256)
        _check_integrity(staged / DB_NAME)
        _cancel_pending_jobs(staged / DB_NAME, now)
        return _swap(staged, data_dir, now)
    except BaseException:
        shutil.rmtree(staged, ignore_errors=True)
        raise
