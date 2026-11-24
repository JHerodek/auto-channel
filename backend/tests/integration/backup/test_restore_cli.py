"""CLI `autochannel restore` (F2-T08, passo 4): sucesso e recusa com código de saída."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from autochannel.backup.create import create_backup_sync
from autochannel.cli import main


def _db(path: Path, label: str) -> None:
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("CREATE TABLE projects (id INTEGER PRIMARY KEY, name TEXT)")
        conn.execute("INSERT INTO projects (name) VALUES (?)", (label,))


def test_restore_restaura_e_sai_com_zero(tmp_path: Path, capsys: object) -> None:
    origem = tmp_path / "origem"
    origem.mkdir()
    _db(origem / "autochannel.db", "do-backup")
    archive = create_backup_sync(
        db_path=origem / "autochannel.db",
        storage_root=tmp_path / "storage-vazio",
        backups_dir=tmp_path / "backups",
        assets=[],
        scope="data",
        now=datetime(2026, 11, 19, 9, 0, 0, tzinfo=UTC),
    )
    destino = tmp_path / "destino"
    destino.mkdir()
    _db(destino / "autochannel.db", "atual")

    assert main(["restore", str(archive), "--data-dir", str(destino)]) == 0
    with closing(sqlite3.connect(destino / "autochannel.db")) as conn:
        assert conn.execute("SELECT name FROM projects").fetchone() == ("do-backup",)


def test_restore_recusado_sai_com_um(tmp_path: Path) -> None:
    arquivo = tmp_path / "nao-e-zip.zip"
    arquivo.write_bytes(b"lixo")
    code = main(["restore", str(arquivo), "--data-dir", str(tmp_path / "dados")])
    assert code == 1
    assert not (tmp_path / "dados").exists()
