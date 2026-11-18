"""Casamento entre as palavras do roteiro e as palavras ouvidas (função pura, sem I/O)."""

from difflib import SequenceMatcher

from autochannel.providers.align.text import normalize_token
from autochannel.providers.tts.port import WordTiming


def match_words(
    script_words: list[str], heard: list[WordTiming], *, total_s: float = 0.0
) -> list[WordTiming]:
    """Cada palavra do ROTEIRO recebe o tempo da palavra OUVIDA correspondente.

    Palavras do roteiro sem par são interpoladas entre a vizinhança (ou de 0 a `total_s`).
    Palavras ouvidas sem par são descartadas. O resultado tem exatamente `len(script_words)`
    itens e os inícios nunca decrescem.
    """
    script_norm = [normalize_token(w) for w in script_words]
    heard_norm = [normalize_token(h.word) for h in heard]
    slots: list[tuple[float, float] | None] = [None] * len(script_words)

    matcher = SequenceMatcher(None, script_norm, heard_norm, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal" or (tag == "replace" and (i2 - i1) == (j2 - j1)):
            for offset in range(i2 - i1):
                timing = heard[j1 + offset]
                slots[i1 + offset] = (timing.start_s, timing.end_s)

    times = _fill_gaps(slots, total_s)
    return [
        WordTiming(word=word, start_s=start, end_s=end)
        for word, (start, end) in zip(script_words, times, strict=True)
    ]


def _fill_gaps(
    slots: list[tuple[float, float] | None], total_s: float
) -> list[tuple[float, float]]:
    """Distribui uniformemente as palavras sem par entre o fim anterior e o início seguinte."""
    result: list[tuple[float, float]] = []
    index = 0
    while index < len(slots):
        known = slots[index]
        if known is not None:
            result.append(known)
            index += 1
            continue
        run_end = index
        while run_end < len(slots) and slots[run_end] is None:
            run_end += 1
        left = result[-1][1] if result else 0.0
        next_slot = slots[run_end] if run_end < len(slots) else None
        right = next_slot[0] if next_slot is not None else total_s
        right = max(right, left)
        step = (right - left) / (run_end - index)
        for offset in range(run_end - index):
            result.append((left + step * offset, left + step * (offset + 1)))
        index = run_end
    return result
