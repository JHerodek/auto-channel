"""Escolha do backend de render pela ordem configurada (F6-T03b). Função pura."""

from dataclasses import dataclass


@dataclass(frozen=True)
class BackendState:
    name: str  # "inline" | "agent" | "lambda"
    available: bool  # agente online? Lambda dentro do teto?
    in_flight: int
    limit: int


def choose_backend(order: list[str], states: dict[str, BackendState]) -> str | None:
    """Primeiro da ordem com `available` e `in_flight < limit`. Nenhum → `None` (job espera)."""
    for name in order:
        state = states.get(name)
        if state is not None and state.available and state.in_flight < state.limit:
            return name
    return None
