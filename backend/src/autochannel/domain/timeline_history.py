"""Pilhas de desfazer e refazer do editor (F3-T11b, passo 1): puras, sem I/O.

Cada entrada guarda a operação para frente e a inversa (snapshot). Uma operação nova limpa a
pilha de refazer. Limite de 200 itens na pilha de desfazer.
"""

from typing import Any, TypedDict

from autochannel.domain.errors import DomainError
from autochannel.domain.timeline_doc import Doc, clone
from autochannel.domain.timeline_ops import apply_op

MAX_HISTORY = 200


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
    return {"undo": undo, "redo": []}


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
