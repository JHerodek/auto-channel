"""Locks e PIDs órfãos no `--repair` (F2-T11, passo 4).

O servidor grava `data/autochannel.pid` ao subir (PID e hora de início) e o remove ao desligar.
Se o arquivo sobrou de uma queda, o reparo o remove. Se o processo ainda é um servidor nosso, o
reparo só avisa. Só `*.tmp` soltos no topo de `data/` são apagados: arquivos `-journal` nunca,
porque podem ser o journal de um rollback pendente do SQLite.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

import psutil

from autochannel.repair.report import Status, StepResult

PID_FILE_NAME = "autochannel.pid"
SERVER_EXECUTABLES = frozenset({"autochannel-server", "autochannel-server.exe"})
ORPHAN_SUFFIXES = (".tmp",)
# Processo criado bem depois da gravação do PID = PID reaproveitado por outro programa.
START_TOLERANCE = timedelta(seconds=120)
STEP_PID = "processo em execução"
STEP_ORPHANS = "arquivos temporários"

ProcessState = Literal["absent", "ours", "other", "unknown"]


def write_pid_file(data_dir: Path, pid: int, started_at: datetime) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / PID_FILE_NAME).write_text(f"{pid}\n{started_at.isoformat()}\n", encoding="utf-8")


def remove_pid_file(data_dir: Path) -> None:
    (data_dir / PID_FILE_NAME).unlink(missing_ok=True)


def _read_pid_file(path: Path) -> tuple[int | None, datetime | None]:
    try:
        lines = path.read_text(encoding="utf-8").split()
    except OSError:
        return None, None
    try:
        pid = int(lines[0])
    except (IndexError, ValueError):
        return None, None
    try:
        started = datetime.fromisoformat(lines[1])
    except (IndexError, ValueError):
        return pid, None
    return pid, started if started.tzinfo else started.replace(tzinfo=UTC)


def _process_state(pid: int, started_at: datetime | None) -> ProcessState:
    try:
        proc = psutil.Process(pid)
        created = datetime.fromtimestamp(proc.create_time(), UTC)
        exe_name = Path(proc.exe()).name.lower()
        cmdline = proc.cmdline()
    except psutil.NoSuchProcess:
        return "absent"
    except psutil.AccessDenied:
        return "unknown"
    if started_at is not None and created > started_at + START_TOLERANCE:
        return "other"  # o PID foi reaproveitado por um processo que começou depois do servidor
    if exe_name in SERVER_EXECUTABLES or _is_dev_server(cmdline):
        return "ours"
    return "other"


def _is_dev_server(cmdline: list[str]) -> bool:
    """`python -m autochannel` ou o script `autochannel`, sem casar `--cov=autochannel` etc."""
    for index, part in enumerate(cmdline):
        if part == "-m" and cmdline[index + 1 : index + 2] == ["autochannel"]:
            return True
        if Path(part).name.lower() in {"autochannel", "autochannel.exe"} | SERVER_EXECUTABLES:
            return True
    return False


def check_pid_file(data_dir: Path) -> StepResult:
    """Remove o PID órfão. Com processo de servidor em execução, só avisa e não mexe em nada."""
    path = data_dir / PID_FILE_NAME
    if not path.exists():
        return StepResult(STEP_PID, Status.OK, "nenhum processo do Auto-Channel registrado")
    pid, started = _read_pid_file(path)
    if pid is None:
        path.unlink()
        return StepResult(STEP_PID, Status.FIXED, "arquivo de PID inválido removido")
    state = _process_state(pid, started)
    if state == "ours":
        return StepResult(
            STEP_PID,
            Status.WARN,
            f"há um Auto-Channel em execução (PID {pid}); feche-o antes de reparar",
        )
    if state == "unknown":
        return StepResult(
            STEP_PID,
            Status.WARN,
            f"não foi possível confirmar se o PID {pid} é o Auto-Channel; feche-o antes de reparar",
        )
    path.unlink()
    return StepResult(STEP_PID, Status.FIXED, f"PID órfão removido (processo {pid} não é o app)")


def clean_orphan_files(data_dir: Path) -> StepResult:
    """Apaga `*.tmp` soltos no topo de `data/`. Não entra em subpastas nem em arquivos de banco."""
    removed = 0
    for entry in data_dir.iterdir():
        if entry.is_file() and entry.name.endswith(ORPHAN_SUFFIXES):
            entry.unlink()
            removed += 1
    if removed:
        return StepResult(
            STEP_ORPHANS, Status.FIXED, f"{removed} arquivo(s) temporário(s) removido(s)"
        )
    return StepResult(STEP_ORPHANS, Status.OK, "nenhum arquivo temporário órfão")
