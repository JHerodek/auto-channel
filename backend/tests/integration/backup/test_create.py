"""Criação do zip de backup (F2-T08, passo 3): conteúdo, hashes e retenção."""

import hashlib
import json
import sqlite3
import zipfile
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from autochannel.backup.create import KEEP_BACKUPS, create_backup_sync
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
