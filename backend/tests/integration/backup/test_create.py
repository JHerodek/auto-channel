"""Criação do zip de backup (F2-T08, passo 3): conteúdo, hashes e retenção."""

import hashlib
import json
import os
import sqlite3
import time
import zipfile
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from autochannel.backup.create import (
    KEEP_BACKUPS,
    clean_stale_work,
    create_backup_sync,
    read_assets_sync,
)
from autochannel.backup.manifest import AssetRef, Scope


def _make_db(path: Path) -> None:
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE projects (id INTEGER PRIMARY KEY, name TEXT)")
        conn.execute("INSERT INTO projects (name) VALUES ('Canal de teste')")
        conn.commit()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _storage(root: Path) -> list[AssetRef]:
    thumb = root / "thumbs" / "t1.jpg"
    segment = root / "segments" / "s1.mp4"
    thumb.parent.mkdir(parents=True)
    segment.parent.mkdir(parents=True)
    thumb.write_bytes(b"miniatura-de-teste")
    segment.write_bytes(b"segmento-de-teste" * 10)
    return [
        AssetRef("thumbs/t1.jpg", "thumbnail", "permanent", _sha(b"miniatura-de-teste"), 18),
        AssetRef("segments/s1.mp4", "segment", "temporary", "x" * 64, 170),
    ]


def test_zip_tem_banco_manifesto_e_so_o_escopo_pedido(tmp_path: Path) -> None:
    db = tmp_path / "data" / "autochannel.db"
    db.parent.mkdir()
    _make_db(db)
    storage_root = tmp_path / "data" / "storage"
    assets = _storage(storage_root)
    backups = tmp_path / "backups"
    now = datetime(2026, 11, 19, 10, 0, 0, tzinfo=UTC)

    out = create_backup_sync(
        db_path=db,
        storage_root=storage_root,
        backups_dir=backups,
        assets=assets,
        scope="data",
        now=now,
    )

    assert out.name == "autochannel-20261119-100000-data.zip"
    with zipfile.ZipFile(out) as zf:
        names = set(zf.namelist())
        assert names == {"manifest.json", "autochannel.db", "storage/thumbs/t1.jpg"}
        manifest = json.loads(zf.read("manifest.json"))
        assert manifest["kek_included"] is False
        assert manifest["scope"] == "data"
        db_bytes = zf.read("autochannel.db")
        assert manifest["db_sha256"] == _sha(db_bytes)
        for entry in manifest["files"]:
            assert entry["sha256"] == _sha(zf.read(entry["path"]))
            assert entry["size"] == len(zf.read(entry["path"]))
    assert not any(p.name.startswith(".work-") for p in backups.iterdir())


def test_retencao_mantem_so_os_cinco_mais_recentes(tmp_path: Path) -> None:
    db = tmp_path / "autochannel.db"
    _make_db(db)
    backups = tmp_path / "backups"
    start = datetime(2026, 11, 19, 10, 0, 0, tzinfo=UTC)
    for i in range(7):
        create_backup_sync(
            db_path=db,
            storage_root=tmp_path / "storage",
            backups_dir=backups,
            assets=[],
            scope="data",
            now=start + timedelta(minutes=i),
        )
    names = sorted(p.name for p in backups.glob("autochannel-*.zip"))
    assert len(names) == KEEP_BACKUPS
    assert names[-1] == "autochannel-20261119-100600-data.zip"


def test_dois_backups_no_mesmo_segundo_nao_se_sobrescrevem(tmp_path: Path) -> None:
    db = tmp_path / "autochannel.db"
    _make_db(db)
    backups = tmp_path / "backups"
    now = datetime(2026, 11, 19, 10, 0, 0, tzinfo=UTC)
    paths = [
        create_backup_sync(
            db_path=db,
            storage_root=tmp_path / "storage",
            backups_dir=backups,
            assets=[],
            scope="data",
            now=now,
        )
        for _ in range(2)
    ]

    assert paths[0] != paths[1]
    assert all(p.is_file() for p in paths)


def test_retencao_e_por_escopo_e_nao_apaga_o_unico_full(tmp_path: Path) -> None:
    db = tmp_path / "autochannel.db"
    _make_db(db)
    backups = tmp_path / "backups"
    start = datetime(2026, 11, 19, 10, 0, 0, tzinfo=UTC)

    def make(minute: int, scope: Scope) -> Path:
        return create_backup_sync(
            db_path=db,
            storage_root=tmp_path / "storage",
            backups_dir=backups,
            assets=[],
            scope=scope,
            now=start + timedelta(minutes=minute),
        )

    full = make(0, "full")
    for minute in range(1, 9):  # oito `data` depois do único `full`
        make(minute, "data")

    assert full.is_file()
    assert len(list(backups.glob("*-data.zip"))) == KEEP_BACKUPS


def _backup(tmp_path: Path, assets: object, scope: Scope = "full") -> Path:
    db = tmp_path / "autochannel.db"
    if not db.exists():
        _make_db(db)
    return create_backup_sync(
        db_path=db,
        storage_root=tmp_path / "storage",
        backups_dir=tmp_path / "backups",
        assets=assets,  # type: ignore[arg-type]
        scope=scope,
        now=datetime(2026, 11, 19, 10, 0, 0, tzinfo=UTC),
    )


def test_midia_ja_comprimida_e_guardada_sem_recompressao(tmp_path: Path) -> None:
    storage = tmp_path / "storage"
    storage.mkdir()
    (storage / "a.jpg").write_bytes(b"j" * 1000)
    (storage / "b.txt").write_bytes(b"t" * 1000)
    assets = [
        AssetRef("a.jpg", "thumbnail", "permanent", _sha(b"j" * 1000), 1000),
        AssetRef("b.txt", "font", "permanent", _sha(b"t" * 1000), 1000),
    ]

    out = _backup(tmp_path, assets)

    with zipfile.ZipFile(out) as zf:
        assert zf.getinfo("storage/a.jpg").compress_type == zipfile.ZIP_STORED
        assert zf.getinfo("storage/b.txt").compress_type == zipfile.ZIP_DEFLATED
        assert zf.getinfo("autochannel.db").compress_type == zipfile.ZIP_DEFLATED


def test_chave_invalida_e_arquivo_ausente_nao_derrubam_o_backup(tmp_path: Path) -> None:
    storage = tmp_path / "storage"
    storage.mkdir()
    (storage / "ok.jpg").write_bytes(b"ok")
    assets = [
        AssetRef("ok.jpg", "thumbnail", "permanent", _sha(b"ok"), 2),
        AssetRef("../fora.jpg", "thumbnail", "permanent", "x" * 64, 1),
        AssetRef("sumiu.jpg", "thumbnail", "permanent", "y" * 64, 1),
    ]

    out = _backup(tmp_path, assets)

    with zipfile.ZipFile(out) as zf:
        manifest = json.loads(zf.read("manifest.json"))
        assert [f["path"] for f in manifest["files"]] == ["storage/ok.jpg"]
        assert manifest["missing"] == ["../fora.jpg", "sumiu.jpg"]
        assert "storage/sumiu.jpg" not in zf.namelist()


def test_lista_de_assets_vem_da_copia_do_banco(tmp_path: Path) -> None:
    db = tmp_path / "autochannel.db"
    with closing(sqlite3.connect(db)) as conn:
        conn.execute(
            "CREATE TABLE assets (storage_key TEXT, kind TEXT, retention TEXT,"
            " sha256 TEXT, size_bytes INTEGER)"
        )
        conn.executemany(
            "INSERT INTO assets VALUES (?, ?, ?, ?, ?)",
            [
                ("thumbs/a.jpg", "thumbnail", "permanent", "s1", 1),
                ("thumbs/a.jpg", "thumbnail", "permanent", "s1", 1),  # mesma chave, dois projetos
                ("audio/b.mp3", "audio", "permanent", "s2", 2),
            ],
        )
        conn.commit()
    snapshot_seen: list[Path] = []

    def from_copy(copy: Path) -> list[AssetRef]:
        snapshot_seen.append(copy)
        return read_assets_sync(copy)

    out = _backup(tmp_path, from_copy)

    # A função recebeu a CÓPIA (dentro da pasta de trabalho), não o banco vivo.
    assert snapshot_seen[0] != db
    assert snapshot_seen[0].parent.name.startswith(".work-")
    with zipfile.ZipFile(out) as zf:
        assert json.loads(zf.read("manifest.json"))["missing"] == ["audio/b.mp3", "thumbs/a.jpg"]
    assert sorted(a.key for a in read_assets_sync(db)) == ["audio/b.mp3", "thumbs/a.jpg"]


def test_read_assets_sync_sem_tabela_devolve_lista_vazia(tmp_path: Path) -> None:
    db = tmp_path / "autochannel.db"
    _make_db(db)

    assert read_assets_sync(db) == []


def test_pasta_de_trabalho_abandonada_e_limpa_e_a_recente_fica(tmp_path: Path) -> None:
    backups = tmp_path / "backups"
    backups.mkdir()
    stale = backups / ".work-velha"
    fresh = backups / ".work-recente"
    for folder in (stale, fresh):
        folder.mkdir()
        (folder / "autochannel.db").write_bytes(b"copia")
    old = time.time() - 2 * 3600
    os.utime(stale, (old, old))

    removed = clean_stale_work(backups)

    assert removed == [stale]
    assert not stale.exists()
    assert fresh.exists()  # pode ser de outro backup em andamento


def test_criar_backup_limpa_resto_de_um_backup_interrompido(tmp_path: Path) -> None:
    stale = tmp_path / "backups" / ".work-morreu"
    stale.mkdir(parents=True)
    old = time.time() - 2 * 3600
    os.utime(stale, (old, old))

    _backup(tmp_path, [])

    assert not stale.exists()
