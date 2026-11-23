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
    assert not list(tmp_path.glob("destino.restore-tmp-*"))


def test_caminho_absoluto_e_recusado(tmp_path: Path) -> None:
    files = {"autochannel.db": b"x", "/etc/passwd": b"x"}
    zip_path = _zip(tmp_path / "ruim.zip", files, _manifest({"autochannel.db": b"x"}))
    with pytest.raises(RestoreError):
        restore_backup(zip_path, tmp_path / "data", current_version=VERSION, now=NOW)


def test_arquivo_adulterado_e_recusado(tmp_path: Path) -> None:
    original = b"miniatura-AAAAAA"
    manifest = _manifest({"autochannel.db": b"x", "storage/t1.jpg": original})
    zip_path = _zip(
        tmp_path / "adulterado.zip",
        {"autochannel.db": b"x", "storage/t1.jpg": b"miniatura-BBBBBB"},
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


def _backup_zip(tmp_path: Path, **manifest_over: object) -> tuple[Path, bytes]:
    db = _make_db_bytes(tmp_path)
    files = {"autochannel.db": db, "storage/t1.jpg": b"jpg"}
    manifest = {**_manifest(files), **manifest_over}
    return _zip(tmp_path / "b.zip", files, manifest), db


def _refused(zip_path: Path, destino: Path, match: str, **kwargs: object) -> None:
    antes = _snapshot(destino)
    with pytest.raises(RestoreError, match=match):
        restore_backup(zip_path, destino, current_version=VERSION, now=NOW, **kwargs)  # type: ignore[arg-type]
    assert _snapshot(destino) == antes
    assert not list(destino.parent.glob("data.restore-tmp-*"))


def test_versao_com_sufixo_nao_derruba_a_restauracao(tmp_path: Path) -> None:
    # Regressão: `0.1.0rc1` era recusada como "versão inválida".
    zip_path, _ = _backup_zip(tmp_path, app_version="0.1.0rc1")
    destino = _data_dir(tmp_path / "destino", "atual")

    assert restore_backup(zip_path, destino, current_version="0.1.0.dev0", now=NOW) is not None


def test_revisao_de_migracao_desconhecida_e_recusada(tmp_path: Path) -> None:
    db = tmp_path / "novo.db"
    _make_db(db, "novo")
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("CREATE TABLE alembic_version (version_num TEXT)")
        conn.execute("INSERT INTO alembic_version VALUES ('revisao_do_futuro')")
        conn.commit()
    files = {"autochannel.db": db.read_bytes()}
    zip_path = _zip(tmp_path / "f.zip", files, _manifest(files))
    destino = _data_dir(tmp_path / "destino", "atual")

    _refused(zip_path, destino, "versão mais nova")


def test_tamanho_divergente_do_manifesto_e_recusado(tmp_path: Path) -> None:
    db = _make_db_bytes(tmp_path)
    files = {"autochannel.db": db, "storage/t1.jpg": b"jpg"}
    manifest = _manifest(files)
    manifest["files"][0]["size"] = 1  # type: ignore[index]
    zip_path = _zip(tmp_path / "b.zip", files, manifest)
    destino = _data_dir(tmp_path / "destino", "atual")

    _refused(zip_path, destino, "tamanho divergente")


def test_sem_espaco_em_disco_e_recusado_antes_de_extrair(tmp_path: Path) -> None:
    zip_path, _ = _backup_zip(tmp_path)
    destino = _data_dir(tmp_path / "destino", "atual")

    _refused(zip_path, destino, "espaço em disco", free_bytes=0)


def test_manifesto_malformado_vira_restore_error(tmp_path: Path) -> None:
    db = _make_db_bytes(tmp_path)
    zip_path = tmp_path / "m.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("manifest.json", json.dumps(["nao", "e", "dict"]))
        zf.writestr("autochannel.db", db)
    destino = _data_dir(tmp_path / "destino", "atual")

    _refused(zip_path, destino, "manifesto")


def test_manifesto_sem_campos_vira_restore_error(tmp_path: Path) -> None:
    db = _make_db_bytes(tmp_path)
    zip_path = tmp_path / "m.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("manifest.json", json.dumps({"format": 1, "app_version": "0.1.0"}))
        zf.writestr("autochannel.db", db)
    destino = _data_dir(tmp_path / "destino", "atual")

    _refused(zip_path, destino, "incompleto")


def test_nomes_que_colidem_no_windows_sao_recusados(tmp_path: Path) -> None:
    db = _make_db_bytes(tmp_path)
    files = {"autochannel.db": db, "storage/a.mp4": b"1", "storage/A.mp4": b"2"}
    zip_path = _zip(tmp_path / "c.zip", files, _manifest(files))
    destino = _data_dir(tmp_path / "destino", "atual")

    _refused(zip_path, destino, "equivalentes")


def test_banco_em_uso_por_outro_escritor_e_recusado(tmp_path: Path) -> None:
    zip_path, _ = _backup_zip(tmp_path)
    destino = _data_dir(tmp_path / "destino", "atual")
    writer = sqlite3.connect(destino / "autochannel.db", isolation_level=None)
    try:
        writer.execute("BEGIN IMMEDIATE")  # o backend em meio a uma escrita
        # O Windows não deixa ler o banco travado: confere só que nada mudou ao lado dele.
        with pytest.raises(RestoreError, match="em uso"):
            restore_backup(zip_path, destino, current_version=VERSION, now=NOW)
        assert (destino / "storage" / "thumbs" / "t1.jpg").read_bytes() == b"miniatura-atual"
        assert not list(destino.parent.glob("data.restore-tmp-*"))
        assert not list(destino.parent.glob("data.antes-*"))
    finally:
        writer.close()
