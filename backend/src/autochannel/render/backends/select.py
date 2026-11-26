"""Escolha do backend de render por segmento (F6-T03b, passo 1). Função pura, sem I/O.

A ordem vem de `RENDER_BACKENDS`. Vale o primeiro backend da ordem que está disponível e com
vaga (`in_flight < limit`). Sem nenhum, devolve `None`: o job espera na fila.
"""

from dataclasses import dataclass

KNOWN_BACKENDS = frozenset({"inline", "agent", "lambda"})


@dataclass(frozen=True)
class BackendState:
    name: str  # "inline" | "agent" | "lambda"
    available: bool  # agente online? Lambda dentro do teto?
    in_flight: int
    limit: int


def choose_backend(order: list[str], states: dict[str, BackendState]) -> str | None:
    for name in order:
        state = states.get(name)
        if state is not None and state.available and state.in_flight < state.limit:
            return name
    return None
