"""Restauração segura de um backup (F2-T08, passo 4). Só com o backend parado.

Ordem: valida o manifesto, os nomes e os tamanhos dentro do zip; extrai para uma pasta temporária
confirmando o SHA-256 de cada arquivo; confere o `integrity_check` e a revisão de migração do
banco; só então troca a pasta de dados. A pasta atual é guardada (não apagada). Qualquer falha
antes da troca deixa os dados intactos.
"""

import hashlib
import json
import re
import shutil
import sqlite3
import uuid
import zipfile
import zlib
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from autochannel.backup.manifest import FORMAT
from autochannel.db.migrate import is_known_revision

DB_NAME = "autochannel.db"
MANIFEST_NAME = "manifest.json"
STORAGE_PREFIX = "storage/"
CHUNK = 1024 * 1024
MAX_MANIFEST_BYTES = 10 * 1024 * 1024
# Folga de disco além do que o zip diz que vai ocupar (banco e arquivos temporários).
DISK_MARGIN_BYTES = 64 * 1024 * 1024
_VERSION_PREFIX = re.compile(r"\d+(?:\.\d+)*")


class RestoreError(Exception):
    """Restauração recusada. Os dados atuais continuam como estavam."""


def _version_tuple(version: str) -> tuple[int, ...]:
    """Números iniciais da versão; sufixos como `rc1` ou `.dev0` não derrubam a comparação."""
    found = _VERSION_PREFIX.match(version)
    if found is None:
        raise RestoreError(f"versão do backup inválida: {version!r}")
    return tuple(int(part) for part in found.group().split("."))


def _check_member_name(name: str) -> None:
    """Recusa caminho absoluto, `..`, barra invertida, drive e tudo fora do formato esperado."""
    if not name or "\\" in name or ":" in name or name.startswith("/"):
        raise RestoreError(f"entrada suspeita no backup: {name!r}")
    if any(part in ("..", "") for part in PurePosixPath(name).parts):
        raise RestoreError(f"entrada suspeita no backup: {name!r}")
    if name not in (MANIFEST_NAME, DB_NAME) and not name.startswith(STORAGE_PREFIX):
        raise RestoreError(f"entrada não esperada no backup: {name!r}")


def _check_name_collisions(names: list[str]) -> None:
    """No NTFS `a.mp4` e `A.mp4` (ou `a.` e `a`) são o mesmo arquivo: a segunda sobrescreveria."""
    seen: set[str] = set()
    for name in names:
        folded = "/".join(part.rstrip(". ") for part in name.casefold().split("/"))
        if folded in seen:
            raise RestoreError(f"entradas com nomes equivalentes no backup: {name!r}")
        seen.add(folded)


def _read_manifest(zf: zipfile.ZipFile, current_version: str) -> dict[str, Any]:
    try:
        info = zf.getinfo(MANIFEST_NAME)
    except KeyError as exc:
        raise RestoreError("backup sem manifesto válido") from exc
    if info.file_size > MAX_MANIFEST_BYTES:
        raise RestoreError("manifesto do backup grande demais")
    try:
        manifest = json.loads(zf.read(info))
    except (ValueError, RuntimeError, zipfile.BadZipFile, zlib.error) as exc:
        raise RestoreError("backup sem manifesto válido") from exc
    if not isinstance(manifest, dict):
        raise RestoreError("backup sem manifesto válido")
    if manifest.get("format") != FORMAT:
        raise RestoreError("formato de backup não suportado")
    if _version_tuple(str(manifest.get("app_version", ""))) > _version_tuple(current_version):
        raise RestoreError("backup de versão mais nova que esta instalação")
    return manifest


def _expected(manifest: dict[str, Any]) -> tuple[dict[str, str], dict[str, int]]:
    """Hashes esperados por entrada e tamanhos declarados (só dos arquivos do storage)."""
    try:
        hashes = {DB_NAME: str(manifest["db_sha256"])}
        sizes: dict[str, int] = {}
        for entry in manifest["files"]:
            path = str(entry["path"])
            if not path.startswith(STORAGE_PREFIX):
                raise RestoreError(f"entrada de manifesto inesperada: {path!r}")
            size = entry["size"]
            if not isinstance(size, int) or isinstance(size, bool) or size < 0:
                raise RestoreError(f"tamanho inválido no manifesto: {path!r}")
            hashes[path] = str(entry["sha256"])
            sizes[path] = size
    except (KeyError, TypeError, AttributeError) as exc:
        raise RestoreError("manifesto do backup incompleto ou malformado") from exc
    return hashes, sizes


def _check_sizes(
    zf: zipfile.ZipFile, sizes: dict[str, int], free_bytes: int, margin: int = DISK_MARGIN_BYTES
) -> None:
    """Confere os tamanhos do zip com o manifesto e se cabe em disco, antes de extrair."""
    total = 0
    for info in zf.infolist():
        if info.filename == MANIFEST_NAME:
            continue
        declared = sizes.get(info.filename)
        if declared is not None and info.file_size != declared:
            raise RestoreError(f"tamanho divergente do manifesto: {info.filename!r}")
        total += info.file_size
    if total + margin > free_bytes:
        raise RestoreError("sem espaço em disco suficiente para restaurar este backup")


def _extract_verified(
    zf: zipfile.ZipFile, name: str, target: Path, sha256: str, max_bytes: int | None
) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    written = 0
    with zf.open(name) as reader, target.open("wb") as writer:
        while chunk := reader.read(CHUNK):
            written += len(chunk)
            if max_bytes is not None and written > max_bytes:
                raise RestoreError(f"arquivo maior que o declarado no backup: {name}")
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


def _check_migration(db: Path) -> None:
    """Recusa um banco cuja revisão de migração esta instalação não conhece (versão mais nova).

    Sem isso a restauração passaria e o app não subiria depois (`upgrade` falha em revisão
    desconhecida). Banco sem `alembic_version` (backup antigo ou de teste) passa.
    """
    try:
        with closing(sqlite3.connect(db)) as conn:
            has_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'alembic_version'"
            ).fetchone()
            row = (
                conn.execute("SELECT version_num FROM alembic_version").fetchone()
                if has_table
                else None
            )
    except sqlite3.DatabaseError as exc:
        raise RestoreError("banco do backup está corrompido") from exc
    if row is not None and not is_known_revision(str(row[0])):
        raise RestoreError("banco do backup é de uma versão mais nova que esta instalação")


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


def _ensure_not_in_use(data_dir: Path) -> None:
    """Recusa restaurar enquanto outro processo escreve no banco atual (o backend rodando).

    `BEGIN IMMEDIATE` falha se há um escritor ativo. Não pega um servidor ocioso: no Windows a
    troca de pastas falha sozinha nesse caso (tratada em `_swap`); o desktop para o backend antes.
    """
    db = data_dir / DB_NAME
    if not db.is_file():
        return
    try:
        with closing(sqlite3.connect(db, timeout=0, isolation_level=None)) as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("ROLLBACK")
    except sqlite3.OperationalError as exc:
        raise RestoreError("o banco está em uso: feche o Auto-Channel antes de restaurar") from exc


def _swap(staged: Path, data_dir: Path, now: datetime) -> Path | None:
    """Troca a pasta de dados pela extraída. A anterior é mantida ao lado, nunca apagada."""
    kept: Path | None = None
    if data_dir.exists():
        stamp = f"{now:%Y%m%d-%H%M%S}"
        kept = data_dir.with_name(f"{data_dir.name}.antes-da-restauracao-{stamp}")
        if kept.exists():  # duas restaurações no mesmo segundo
            kept = kept.with_name(f"{kept.name}-{uuid.uuid4().hex[:6]}")
        try:
            data_dir.rename(kept)
        except OSError as exc:  # no Windows: arquivos abertos pelo backend
            raise RestoreError(
                "não foi possível mover os dados atuais: feche o aplicativo"
            ) from exc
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
    free_bytes: int | None = None,
) -> Path | None:
    """Restaura `zip_path` em `data_dir`. Devolve a pasta anterior guardada (ou None).

    `free_bytes` existe para teste; o padrão é o espaço livre do disco da pasta de dados.
    """
    _ensure_not_in_use(data_dir)
    staged = data_dir.with_name(f"{data_dir.name}.restore-tmp-{uuid.uuid4().hex[:8]}")
    try:
        try:
            zf_ctx = zipfile.ZipFile(zip_path)
        except zipfile.BadZipFile as exc:
            raise RestoreError("o arquivo não é um backup .zip válido") from exc
        with zf_ctx as zf:
            names = zf.namelist()
            for name in names:
                _check_member_name(name)
            _check_name_collisions(names)
            manifest = _read_manifest(zf, current_version)
            hashes, sizes = _expected(manifest)
            if set(names) != set(hashes) | {MANIFEST_NAME} or len(names) != len(set(names)):
                raise RestoreError("conteúdo do zip não bate com o manifesto")
            if free_bytes is None:
                free_bytes = shutil.disk_usage(data_dir.parent).free
            _check_sizes(zf, sizes, free_bytes)
            staged.mkdir(parents=True)
            for name, sha256 in hashes.items():
                target = staged / name
                if not target.resolve().is_relative_to(staged.resolve()):
                    raise RestoreError(f"entrada suspeita no backup: {name!r}")
                _extract_verified(zf, name, target, sha256, sizes.get(name))
        _check_integrity(staged / DB_NAME)
        _check_migration(staged / DB_NAME)
        _cancel_pending_jobs(staged / DB_NAME, now)
        return _swap(staged, data_dir, now)
    except (zipfile.BadZipFile, RuntimeError, zlib.error) as exc:
        shutil.rmtree(staged, ignore_errors=True)
        raise RestoreError("o backup está corrompido ou protegido por senha") from exc
    except BaseException:
        shutil.rmtree(staged, ignore_errors=True)
        raise
