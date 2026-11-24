"""Comparação de roteiros (F3-T04, passo 2): puro, sem I/O.

Cenas são casadas pela posição quando as duas versões têm o mesmo número de cenas; quando a
contagem difere, casa-se por similaridade do texto (`SequenceMatcher` > 0.6), em ordem.
Dentro de uma cena editada, a narração sai em diff de palavras (`difflib`).
"""

from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Literal

SIMILARITY_THRESHOLD = 0.6

SceneStatus = Literal["unchanged", "edited", "added", "removed"]
WordOp = Literal["equal", "insert", "delete"]


@dataclass(frozen=True)
class WordChange:
    op: WordOp
    text: str


@dataclass(frozen=True)
class SceneDiff:
    status: SceneStatus
    before_position: int | None
    after_position: int | None
    words: list[WordChange] = field(default_factory=list)


def _similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def word_diff(before: str, after: str) -> list[WordChange]:
    """Diff de palavras: `equal` mantém, `insert` é o que foi acrescentado, `delete` o que saiu."""
    old, new = before.split(), after.split()
    changes: list[WordChange] = []
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, old, new).get_opcodes():
        if tag == "equal":
            changes.append(WordChange("equal", " ".join(old[i1:i2])))
            continue
        if i2 > i1:
            changes.append(WordChange("delete", " ".join(old[i1:i2])))
        if j2 > j1:
            changes.append(WordChange("insert", " ".join(new[j1:j2])))
    return changes


def _pairs(before: list[str], after: list[str]) -> list[tuple[int | None, int | None]]:
    """Pares (posição antiga, posição nova); `None` marca cena removida ou acrescentada."""
    if len(before) == len(after):
        return [(index, index) for index in range(len(before))]
    pairs: list[tuple[int | None, int | None]] = []
    cursor = 0
    for old_index, old_text in enumerate(before):
        best: int | None = None
        best_score = SIMILARITY_THRESHOLD
        for new_index in range(cursor, len(after)):
            score = _similarity(old_text, after[new_index])
            if score > best_score:
                best, best_score = new_index, score
        if best is None:
            pairs.append((old_index, None))
            continue
        for skipped in range(cursor, best):
            pairs.append((None, skipped))
        pairs.append((old_index, best))
        cursor = best + 1
    for leftover in range(cursor, len(after)):
        pairs.append((None, leftover))
    return pairs


def diff_scripts(before: list[str], after: list[str]) -> list[SceneDiff]:
    """Compara as narrações de duas versões, cena a cena, na ordem da versão nova."""
    result: list[SceneDiff] = []
    for old_index, new_index in _pairs(before, after):
        if old_index is not None and new_index is not None:
            old_text, new_text = before[old_index], after[new_index]
            if old_text == new_text:
                result.append(SceneDiff("unchanged", old_index, new_index))
            else:
                result.append(
                    SceneDiff("edited", old_index, new_index, word_diff(old_text, new_text))
                )
        elif old_index is not None:
            result.append(SceneDiff("removed", old_index, None))
        else:
            result.append(SceneDiff("added", None, new_index))
    return result
