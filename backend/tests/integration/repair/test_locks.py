import os
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import psutil

from autochannel.repair.locks import (
    PID_FILE_NAME,
    _is_dev_server,
    check_pid_file,
    clean_orphan_files,
    write_pid_file,
)
from autochannel.repair.report import Status


def _dead_pid() -> int:
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


def test_pid_of_dead_process_is_removed(tmp_path: Path) -> None:
    write_pid_file(tmp_path, _dead_pid(), datetime.now(UTC))

    result = check_pid_file(tmp_path)

    assert result.status is Status.FIXED
    assert not (tmp_path / PID_FILE_NAME).exists()


def test_pid_of_another_program_is_removed(tmp_path: Path) -> None:
    # O processo de teste é o próprio Python, que não se chama autochannel-server.
    write_pid_file(tmp_path, psutil.Process().pid, datetime.now(UTC))

    result = check_pid_file(tmp_path)

    assert result.status is Status.FIXED
    assert not (tmp_path / PID_FILE_NAME).exists()


def _long_running_server_copy(tmp_path: Path) -> tuple[Path, list[str]]:
    """Cópia de um executável do sistema com o nome do servidor, que dorme por ~60 s.

    Não se copia o próprio Python: no Windows a cópia não acha as DLLs e morre na hora.
    """
    if os.name == "nt":
        source = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "PING.EXE"
        fake_server = tmp_path / "autochannel-server.exe"
        args = ["-n", "60", "127.0.0.1"]
    else:
        source = Path(shutil.which("sleep") or "/bin/sleep")
        fake_server = tmp_path / "autochannel-server"
        args = ["60"]
    shutil.copy(source, fake_server)
    return fake_server, args


def _wait_for_exec(pid: int, executable_name: str, timeout_s: float = 10.0) -> None:
    """Espera o filho trocar a imagem do fork pelo executável do servidor falso.

    Um `sleep` fixo era corrida: em runner lento, antes do `exec` o processo ainda parece
    "outro" para o reparo, e o teste lê uma morte de PID órfão que não aconteceu.
    """
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            if Path(psutil.Process(pid).exe()).name == executable_name:
                return
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
        time.sleep(0.02)
    raise AssertionError(f"o processo {pid} não virou {executable_name} em {timeout_s} s")


def test_running_server_only_warns_and_keeps_file(tmp_path: Path) -> None:
    fake_server, args = _long_running_server_copy(tmp_path)
    proc = subprocess.Popen(  # noqa: S603 - cópia de executável do sistema, sem shell
        [str(fake_server), *args]
    )
    try:
        _wait_for_exec(proc.pid, fake_server.name)
        write_pid_file(tmp_path, proc.pid, datetime.now(UTC))

        result = check_pid_file(tmp_path)

        assert result.status is Status.WARN
        assert (tmp_path / PID_FILE_NAME).exists()
    finally:
        proc.kill()
        proc.wait()


def test_corrupt_pid_file_is_removed(tmp_path: Path) -> None:
    (tmp_path / PID_FILE_NAME).write_text("não é um pid\n", encoding="utf-8")

    assert check_pid_file(tmp_path).status is Status.FIXED
    assert not (tmp_path / PID_FILE_NAME).exists()


def test_no_pid_file_is_ok(tmp_path: Path) -> None:
    assert check_pid_file(tmp_path).status is Status.OK


def test_orphan_temp_files_only_in_data_top_level(tmp_path: Path) -> None:
    data = tmp_path / "data"
    storage = data / "storage"
    storage.mkdir(parents=True)
    (data / "autochannel.db-journal").write_bytes(b"j")  # journal pode ser de rollback: intocável
    (data / "render.tmp").write_bytes(b"t")
    (data / "autochannel.db").write_bytes(b"db")
    (storage / "keep.tmp").write_bytes(b"keep")

    result = clean_orphan_files(data)

    assert result.status is Status.FIXED
    assert (data / "autochannel.db-journal").exists()
    assert not (data / "render.tmp").exists()
    assert (data / "autochannel.db").exists()
    assert (storage / "keep.tmp").exists()


def test_reused_pid_of_a_later_process_is_treated_as_other(tmp_path: Path) -> None:
    # Registro de um servidor que teria começado há horas: o processo atual é posterior.
    from datetime import timedelta

    write_pid_file(tmp_path, psutil.Process().pid, datetime.now(UTC) - timedelta(hours=3))

    result = check_pid_file(tmp_path)

    assert result.status is Status.FIXED
    assert not (tmp_path / PID_FILE_NAME).exists()


def test_dev_server_detection_ignores_substring_matches() -> None:
    # pytest --cov=autochannel não é o servidor (regressão do CI da main)
    assert not _is_dev_server(["python", "-m", "pytest", "--cov=autochannel", "tests"])
    assert _is_dev_server(["python", "-m", "autochannel", "serve"])
    assert _is_dev_server(["python", "/venv/bin/autochannel", "serve"])
    assert _is_dev_server(["/opt/app/autochannel-server.exe"])
