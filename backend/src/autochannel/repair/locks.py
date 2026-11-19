"""Locks e PIDs órfãos no `--repair` (F2-T11, passo 4).

O servidor grava `data/autochannel.pid` ao subir e o remove ao desligar. Se o arquivo sobrou de
uma queda, o reparo o remove. Se o processo ainda é um servidor nosso, o reparo só avisa.
Arquivos temporários órfãos são apagados apenas no topo de `data/` (nunca em `storage/`).
"""

from datetime import datetime
from pathlib import Path
from typing import Literal

import psutil

from autochannel.repair.report import Status, StepResult

PID_FILE_NAME = "autochannel.pid"
SERVER_EXECUTABLES = frozenset({"autochannel-server", "autochannel-server.exe"})
ORPHAN_SUFFIXES = (".tmp", "-journal")
STEP_PID = "processo em execução"
STEP_ORPHANS = "arquivos temporários"

ProcessState = Literal["absent", "ours", "other", "unknown"]


def write_pid_file(data_dir: Path, pid: int, started_at: datetime) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / PID_FILE_NAME).write_text(f"{pid}\n{started_at.isoformat()}\n", encoding="utf-8")


def remove_pid_file(data_dir: Path) -> None:
    (data_dir / PID_FILE_NAME).unlink(missing_ok=True)


def _read_pid(path: Path) -> int | None:
    try:
        return int(path.read_text(encoding="utf-8").split()[0])
    except (OSError, ValueError, IndexError):
        return None


def _process_state(pid: int) -> ProcessState:
    try:
        exe_name = Path(psutil.Process(pid).exe()).name.lower()
    except psutil.NoSuchProcess:
        return "absent"
    except psutil.AccessDenied:
        return "unknown"
    return "ours" if exe_name in SERVER_EXECUTABLES else "other"


def check_pid_file(data_dir: Path) -> StepResult:
    """Remove o PID órfão. Com processo de servidor em execução, só avisa e não mexe em nada."""
    path = data_dir / PID_FILE_NAME
    if not path.exists():
        return StepResult(STEP_PID, Status.OK, "nenhum processo do Auto-Channel registrado")
    pid = _read_pid(path)
    if pid is None:
        path.unlink()
        return StepResult(STEP_PID, Status.FIXED, "arquivo de PID inválido removido")
    state = _process_state(pid)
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
    """Apaga `*.tmp` e `*-journal` soltos no topo de `data/`. Não entra em subpastas."""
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
