"""Pilhas de desfazer e refazer do editor (F3-T11b, passo 1): puras, sem I/O.

Cada entrada guarda a operação para frente e a inversa (o delta para o documento anterior, não
o documento inteiro). Uma operação nova limpa a pilha de refazer. Limites: 200 itens na pilha de
desfazer e `MAX_HISTORY_BYTES` de JSON nas duas pilhas juntas (as entradas mais antigas saem).
"""

import json
from typing import Any, TypedDict

from autochannel.domain.errors import DomainError
from autochannel.domain.timeline_doc import Doc, clone
from autochannel.domain.timeline_ops import apply_op

MAX_HISTORY = 200
MAX_HISTORY_BYTES = 1_000_000  # o histórico é regravado a cada operação: fica pequeno


class Entry(TypedDict):
    op: dict[str, Any]
    inverse: dict[str, Any]


class History(TypedDict):
    undo: list[Entry]
    redo: list[Entry]


def empty_history() -> History:
    return {"undo": [], "redo": []}


def record(history: History, op: dict[str, Any], inverse: dict[str, Any]) -> History:
    """Registra uma operação recém-aplicada; a pilha de refazer some."""
    undo = [*history["undo"], Entry(op=op, inverse=inverse)][-MAX_HISTORY:]
    return {"undo": _within_budget(undo), "redo": []}


def _size(entry: Entry) -> int:
    return len(json.dumps(entry, separators=(",", ":"), ensure_ascii=False))


def _within_budget(undo: list[Entry]) -> list[Entry]:
    """Tira as entradas mais antigas até o JSON caber em `MAX_HISTORY_BYTES` (fica a última)."""
    sizes = [_size(entry) for entry in undo]
    total = sum(sizes)
    start = 0
    while total > MAX_HISTORY_BYTES and start < len(undo) - 1:
        total -= sizes[start]
        start += 1
    return undo[start:]


def apply_and_record(doc: Doc, history: History, op: dict[str, Any]) -> tuple[Doc, History]:
    updated, inverse = apply_op(doc, op)
    return updated, record(history, op, inverse)


def undo(doc: Doc, history: History) -> tuple[Doc, History]:
    if not history["undo"]:
        raise DomainError(code="timeline.nothing_to_undo", title="Nada para desfazer", status=409)
    entry = history["undo"][-1]
    restored, _ = apply_op(doc, entry["inverse"])
    return restored, {
        "undo": history["undo"][:-1],
        "redo": [*history["redo"], entry],
    }


def redo(doc: Doc, history: History) -> tuple[Doc, History]:
    if not history["redo"]:
        raise DomainError(code="timeline.nothing_to_redo", title="Nada para refazer", status=409)
    entry = history["redo"][-1]
    reapplied, inverse = apply_op(doc, entry["op"])
    return reapplied, {
        "undo": [*history["undo"], Entry(op=entry["op"], inverse=inverse)],
        "redo": history["redo"][:-1],
    }


def can_undo(history: History) -> bool:
    return bool(history["undo"])


def can_redo(history: History) -> bool:
    return bool(history["redo"])


def snapshot(doc: Doc) -> Doc:
    return clone(doc)
