"""Restauração segura (F2-T08, passo 4): caminhos, hashes, banco e versão; intacto em falha."""

import hashlib
import json
import sqlite3
import zipfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from autochannel.backup.create import create_backup_sync
from autochannel.backup.manifest import AssetRef
from autochannel.backup.restore import RestoreError, restore_backup

NOW = datetime(2026, 11, 19, 12, 0, 0, tzinfo=UTC)
VERSION = "0.1.0"


def _make_db(path: Path, label: str) -> None:
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE projects (id INTEGER PRIMARY KEY, name TEXT)")
        conn.execute("INSERT INTO projects (name) VALUES (?)", (label,))
        conn.commit()


def _data_dir(root: Path, label: str) -> Path:
    data = root / "data"
    (data / "storage" / "thumbs").mkdir(parents=True)
    _make_db(data / "autochannel.db", label)
    (data / "storage" / "thumbs" / "t1.jpg").write_bytes(f"miniatura-{label}".encode())
    return data


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _snapshot(data: Path) -> dict[str, bytes]:
    return {
        p.relative_to(data).as_posix(): p.read_bytes()
        for p in sorted(data.rglob("*"))
        if p.is_file()
    }


def _zip(path: Path, files: dict[str, bytes], manifest: dict[str, object]) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("manifest.json", json.dumps(manifest))
        for name, data in files.items():
            zf.writestr(name, data)
    return path


def _manifest(files: dict[str, bytes], version: str = VERSION) -> dict[str, object]:
    return {
        "format": 1,
        "app_version": version,
        "created_at": "2026-11-19T12:00:00Z",
        "scope": "data",
        "db_sha256": _sha(files["autochannel.db"]),
        "files": [
            {"path": name, "sha256": _sha(data), "size": len(data)}
            for name, data in files.items()
            if name.startswith("storage/")
        ],
        "kek_included": False,
    }


def test_restauracao_feliz_troca_os_dados_e_guarda_a_pasta_anterior(tmp_path: Path) -> None:
    origem = _data_dir(tmp_path / "origem", "backup")
    backup = create_backup_sync(
        db_path=origem / "autochannel.db",
        storage_root=origem / "storage",
        backups_dir=tmp_path / "backups",
        assets=[AssetRef("thumbs/t1.jpg", "thumbnail", "permanent", _sha(b"miniatura-backup"), 16)],
        scope="data",
        now=NOW,
    )
    destino = _data_dir(tmp_path / "destino", "atual")
    antes = _snapshot(destino)

    kept = restore_backup(backup, destino, current_version=VERSION, now=NOW)

    assert kept is not None
    assert kept.name == "data.antes-da-restauracao-20261119-120000"
    assert _snapshot(kept) == antes
    assert (destino / "storage" / "thumbs" / "t1.jpg").read_bytes() == b"miniatura-backup"
    with closing(sqlite3.connect(destino / "autochannel.db")) as conn:
        assert conn.execute("SELECT name FROM projects").fetchone() == ("backup",)


def test_restauracao_cancela_jobs_pendentes_do_snapshot(tmp_path: Path) -> None:
    # Regressão: jobs queued/leased do snapshot voltariam a rodar (backup repetido, upload duplo).
    origem = _data_dir(tmp_path / "origem", "backup")
    with closing(sqlite3.connect(origem / "autochannel.db")) as conn:
        conn.execute(
            "CREATE TABLE jobs (id INTEGER PRIMARY KEY, status TEXT, error TEXT,"
            " finished_at TEXT, lease_owner TEXT, lease_expires_at TEXT)"
        )
        conn.executemany(
            "INSERT INTO jobs (status, lease_owner) VALUES (?, ?)",
            [("queued", None), ("leased", "inline:1"), ("succeeded", None)],
        )
        conn.commit()
    backup = create_backup_sync(
        db_path=origem / "autochannel.db",
        storage_root=origem / "storage",
        backups_dir=tmp_path / "backups",
        assets=[AssetRef("thumbs/t1.jpg", "thumbnail", "permanent", _sha(b"miniatura-backup"), 16)],
        scope="data",
        now=NOW,
    )
    destino = _data_dir(tmp_path / "destino", "atual")

    restore_backup(backup, destino, current_version=VERSION, now=NOW)

    with closing(sqlite3.connect(destino / "autochannel.db")) as conn:
        rows = conn.execute("SELECT status, lease_owner FROM jobs ORDER BY id").fetchall()
        error = conn.execute("SELECT error FROM jobs WHERE id = 1").fetchone()
    assert rows == [("cancelled", None), ("cancelled", None), ("succeeded", None)]
    assert error is not None
    assert json.loads(error[0])["code"] == "backup.restored"


def test_zip_slip_e_recusado_sem_extrair_nada(tmp_path: Path) -> None:
    files = {"autochannel.db": b"x", "../evil.txt": b"pwned"}
    zip_path = _zip(tmp_path / "ruim.zip", files, _manifest({"autochannel.db": b"x"}))
    destino = _data_dir(tmp_path / "destino", "atual")
    antes = _snapshot(destino)

    with pytest.raises(RestoreError):
        restore_backup(zip_path, destino, current_version=VERSION, now=NOW)

    assert not (tmp_path / "evil.txt").exists()
    assert _snapshot(destino) == antes
    assert not (tmp_path / "destino.restore-tmp").exists()


def test_caminho_absoluto_e_recusado(tmp_path: Path) -> None:
    files = {"autochannel.db": b"x", "/etc/passwd": b"x"}
    zip_path = _zip(tmp_path / "ruim.zip", files, _manifest({"autochannel.db": b"x"}))
    with pytest.raises(RestoreError):
        restore_backup(zip_path, tmp_path / "data", current_version=VERSION, now=NOW)


def test_arquivo_adulterado_e_recusado(tmp_path: Path) -> None:
    original = b"miniatura-original"
    manifest = _manifest({"autochannel.db": b"x", "storage/t1.jpg": original})
    zip_path = _zip(
        tmp_path / "adulterado.zip",
        {"autochannel.db": b"x", "storage/t1.jpg": b"miniatura-trocada"},
        manifest,
    )
    destino = _data_dir(tmp_path / "destino", "atual")
    antes = _snapshot(destino)

    with pytest.raises(RestoreError, match="adulterado"):
        restore_backup(zip_path, destino, current_version=VERSION, now=NOW)

    assert _snapshot(destino) == antes


def test_banco_corrompido_e_recusado(tmp_path: Path) -> None:
    garbage = b"isto nao e um banco sqlite" * 50
    zip_path = _zip(
        tmp_path / "corrompido.zip",
        {"autochannel.db": garbage},
        _manifest({"autochannel.db": garbage}),
    )
    destino = _data_dir(tmp_path / "destino", "atual")
    antes = _snapshot(destino)

    with pytest.raises(RestoreError, match="corrompido"):
        restore_backup(zip_path, destino, current_version=VERSION, now=NOW)

    assert _snapshot(destino) == antes


def test_versao_mais_nova_e_recusada(tmp_path: Path) -> None:
    db = _make_db_bytes(tmp_path)
    zip_path = _zip(
        tmp_path / "futuro.zip",
        {"autochannel.db": db},
        _manifest({"autochannel.db": db}, version="9.0.0"),
    )
    with pytest.raises(RestoreError, match="versão mais nova"):
        restore_backup(zip_path, tmp_path / "data", current_version=VERSION, now=NOW)


def _make_db_bytes(tmp_path: Path) -> bytes:
    path = tmp_path / "tmp-banco.db"
    _make_db(path, "x")
    data = path.read_bytes()
    path.unlink()
    return data
