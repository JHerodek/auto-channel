"""Relatório do `--repair` (F2-T11, passo 1). Funções puras, sem I/O."""

from dataclasses import dataclass
from enum import StrEnum


class Status(StrEnum):
    OK = "ok"
    FIXED = "fixed"
    WARN = "warn"
    ATTENTION = "attention"


@dataclass(frozen=True)
class StepResult:
    step: str
    status: Status
    message: str  # pt-BR: causa e ação


def exit_code(results: list[StepResult]) -> int:
    """0 = ok, 1 = avisos, 2 = precisa de atenção."""
    if any(r.status is Status.ATTENTION for r in results):
        return 2
    if any(r.status is Status.WARN for r in results):
        return 1
    return 0
