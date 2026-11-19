import hashlib
import shutil
import sqlite3
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from autochannel.repair.locks import PID_FILE_NAME, write_pid_file
from autochannel.repair.run import KEEP_LOGS, run_repair

NOW = datetime(2026, 11, 19, 12, 0, 0, tzinfo=UTC)


def _tree(root: Path) -> dict[str, str]:
    """SHA-256 de cada arquivo sob `root` (caminho relativo -> hash)."""
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _logs(data: Path) -> list[Path]:
    return sorted((data.parent / "logs").glob("repair-*.log"))


def test_healthy_install_repairs_with_exit_zero_and_writes_log(
    install_dir: Path, fake_ffmpeg: None
) -> None:
    code = run_repair(install_dir, NOW)

    assert code == 0
    (log,) = _logs(install_dir)
    text = log.read_text(encoding="utf-8")
    assert "[ok] integridade: banco íntegro" in text
    assert "Código de saída: 0" in text


def test_corrupted_database_stops_with_exit_two_and_keeps_bytes(
    install_dir: Path, fake_ffmpeg: None
) -> None:
    db = install_dir / "autochannel.db"
    data = bytearray(db.read_bytes())
    middle = len(data) // 2
    data[middle : middle + 4096] = b"\xff" * 4096
    db.write_bytes(bytes(data))
    before = hashlib.sha256(db.read_bytes()).hexdigest()

    code = run_repair(install_dir, NOW)

    assert code == 2
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before
    assert "[attention] integridade" in _logs(install_dir)[0].read_text(encoding="utf-8")


def test_running_server_only_warns_and_changes_nothing(
    install_dir: Path, fake_ffmpeg: None
) -> None:
    fake_server = install_dir.parent / "autochannel-server"
    shutil.copy(sys.executable, fake_server)
    proc = subprocess.Popen(  # noqa: S603 - cópia do próprio Python, sem shell
        [str(fake_server), "-c", "import time; time.sleep(60)"]
    )
    try:
        time.sleep(0.5)
        write_pid_file(install_dir, proc.pid, datetime.now(UTC))
        before = _tree(install_dir)

        code = run_repair(install_dir, NOW)

        assert code == 1
        assert _tree(install_dir) == before
    finally:
        proc.kill()
        proc.wait()


@pytest.mark.parametrize("scenario", ["healthy", "leftover-wal"])
def test_repair_never_changes_user_data(
    install_dir: Path, fake_ffmpeg: None, scenario: str
) -> None:
    storage_before = _tree(install_dir / "storage")
    if scenario == "leftover-wal":
        _leave_large_wal(install_dir)
    rows_before = _count_test_rows(install_dir)

    code = run_repair(install_dir, NOW)

    assert code == 0
    assert _tree(install_dir / "storage") == storage_before
    assert _count_test_rows(install_dir) == rows_before


def test_stale_pid_and_orphans_are_removed(install_dir: Path, fake_ffmpeg: None) -> None:
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    write_pid_file(install_dir, dead.pid, NOW)
    (install_dir / "render.tmp").write_bytes(b"t")
    (install_dir / "autochannel.db-journal").write_bytes(b"")  # zero bytes: o SQLite ignora

    code = run_repair(install_dir, NOW)

    assert code == 0
    assert not (install_dir / PID_FILE_NAME).exists()
    assert not (install_dir / "render.tmp").exists()
    assert (install_dir / "autochannel.db-journal").exists()


def test_only_the_latest_logs_are_kept(install_dir: Path, fake_ffmpeg: None) -> None:
    logs_dir = install_dir.parent / "logs"
    logs_dir.mkdir()
    for minute in range(KEEP_LOGS + 5):
        (logs_dir / f"repair-20261118-{minute:06d}.log").write_text("antigo", encoding="utf-8")

    run_repair(install_dir, NOW)

    kept = _logs(install_dir)
    assert len(kept) == KEEP_LOGS
    assert kept[-1].name == "repair-20261119-120000.log"


def _leave_large_wal(data: Path) -> None:
    """Deixa o WAL com quadros pendentes, como após uma queda.

    Fechar a conexão consolidaria o WAL, então o banco e o -wal são copiados enquanto o escritor
    ainda está aberto e essas cópias é que voltam para a pasta.
    """
    db, wal = data / "autochannel.db", data / "autochannel.db-wal"
    writer = sqlite3.connect(db, isolation_level=None)
    writer.execute("PRAGMA journal_mode=WAL")
    writer.execute("PRAGMA wal_autocheckpoint=0")
    writer.execute("create table if not exists teste_reparo(x text)")
    writer.execute("BEGIN")
    writer.executemany("insert into teste_reparo values(?)", [("y" * 500,)] * 200)
    writer.execute("COMMIT")
    saved = data.parent / "saved"
    saved.mkdir()
    shutil.copy(db, saved / db.name)
    shutil.copy(wal, saved / wal.name)
    writer.close()
    shutil.copy(saved / db.name, db)
    shutil.copy(saved / wal.name, wal)
    shutil.rmtree(saved)
    assert wal.stat().st_size > 0


def _count_test_rows(data: Path) -> int:
    with sqlite3.connect(data / "autochannel.db") as conn:
        try:
            return int(conn.execute("select count(*) from teste_reparo").fetchone()[0])
        except sqlite3.OperationalError:
            return 0


def test_folder_without_database_is_refused_and_nothing_is_created(
    tmp_path: Path, fake_ffmpeg: None
) -> None:
    empty = tmp_path / "data"
    empty.mkdir()

    assert run_repair(empty, NOW) == 2
    assert list(empty.iterdir()) == []
    assert not (tmp_path / "logs").exists()
    assert not (tmp_path / "backups").exists()
