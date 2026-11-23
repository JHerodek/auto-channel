"""Segmentos de junção com `xfade` (F3-T13, passo 1): divisão A/B/J pura, sem I/O.

Para uma transição de `d` quadros (sempre par; ímpar sobe para o par seguinte): A perde os
últimos d/2 quadros, B perde os primeiros d/2, e a junção J tem d quadros, feita de
A[fim-d/2 : fim+d/2] e B[início-d/2 : início+d/2]. Assim A' + J + B' = A + B, sem desvio de áudio.
"""

from dataclasses import dataclass

from autochannel.domain.errors import DomainError


@dataclass(frozen=True)
class JunctionPlan:
    a_frames: int  # A' : quadros de A que ainda são renderizados como cena
    junction_frames: int  # J : quadros do segmento de transição
    b_frames: int  # B' : quadros de B que ainda são renderizados como cena
    d: int  # duração efetiva (par)


def even_duration(d: int) -> int:
    """Transição ímpar sobe para o par seguinte (regra do xfade com metades inteiras)."""
    if d < 2:
        raise DomainError(code="transition.too_short", title="Transição muito curta", status=422)
    return d + (d % 2)


def split_for_junction(a_frames: int, b_frames: int, d: int) -> JunctionPlan:
    """Divide A, B e a junção. Exemplo da ficha: (102, 111, 15) -> A'=94, J=16, B'=103."""
    d = even_duration(d)
    half = d // 2
    if d > min(a_frames, b_frames) // 2:  # regra da timeline: no máximo metade do menor clipe
        raise DomainError(
            code="transition.too_long",
            title="Transição longa demais",
            status=422,
            errors=[{"field": "frame_count", "message": "passa da metade do menor clipe"}],
        )
    return JunctionPlan(
        a_frames=a_frames - half,
        junction_frames=d,
        b_frames=b_frames - half,
        d=d,
    )
