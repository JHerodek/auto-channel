"""Grade de quadros cumulativa (ADR-004): cada cena começa no quadro que o seu instante pede.

`frame_i = round_half_up(t_i x fps)`; a cena i ocupa `frame_{i+1} - frame_i` quadros. Assim a soma
das cenas é sempre `round(total x fps)`, sem o desvio que acumularia se cada cena fosse arredondada
sozinha. O arredondamento é "meio para cima", não o `round` de Python (que faz meio para o par).
"""

import itertools
import math


def round_half_up(value: float) -> int:
    return math.floor(value + 0.5)


def build_frame_grid(boundaries_s: list[float], fps: int) -> list[tuple[int, int]]:
    """boundaries_s = [0, t1, ..., total]. Devolve [(start_frame, frame_count), ...]."""
    if len(boundaries_s) < 2:
        raise ValueError("são necessárias pelo menos duas fronteiras (início e fim)")
    if boundaries_s[0] != 0:
        raise ValueError("a primeira fronteira precisa ser 0")
    if any(later <= earlier for earlier, later in itertools.pairwise(boundaries_s)):
        raise ValueError("as fronteiras precisam crescer estritamente")
    frames = [round_half_up(t * fps) for t in boundaries_s]
    return [(start, end - start) for start, end in itertools.pairwise(frames)]
