"""Escolha de backend por ordem, disponibilidade e vaga (F6-T03b, passo 1)."""

import pytest

from autochannel.render.backends.select import BackendState, choose_backend


def _state(name: str, *, available: bool, in_flight: int = 0, limit: int = 5) -> BackendState:
    return BackendState(name=name, available=available, in_flight=in_flight, limit=limit)


@pytest.mark.parametrize(
    ("order", "states", "expected"),
    [
        # 1) agente offline, Lambda com vaga: a ordem manda e o Lambda leva
        (
            ["agent", "lambda", "inline"],
            {
                "agent": _state("agent", available=False),
                "lambda": _state("lambda", available=True, in_flight=2),
                "inline": _state("inline", available=True),
            },
            "lambda",
        ),
        # 2) agente offline e Lambda sem vaga (5/5): cai para o inline
        (
            ["agent", "lambda", "inline"],
            {
                "agent": _state("agent", available=False),
                "lambda": _state("lambda", available=True, in_flight=5, limit=5),
                "inline": _state("inline", available=True),
            },
            "inline",
        ),
        # 3) agente online com vaga vence quando é o primeiro da ordem
        (
            ["agent", "lambda", "inline"],
            {
                "agent": _state("agent", available=True, in_flight=0, limit=1),
                "lambda": _state("lambda", available=True),
                "inline": _state("inline", available=True),
            },
            "agent",
        ),
        # 4) agente sem vaga (in_flight = limit) não conta como disponível
        (
            ["agent", "inline"],
            {
                "agent": _state("agent", available=True, in_flight=1, limit=1),
                "inline": _state("inline", available=True),
            },
            "inline",
        ),
        # 5) nenhum disponível: None (o job espera na fila)
        (
            ["agent", "lambda"],
            {
                "agent": _state("agent", available=False),
                "lambda": _state("lambda", available=False),
            },
            None,
        ),
    ],
)
def test_choose_backend_table(
    order: list[str], states: dict[str, BackendState], expected: str | None
) -> None:
    assert choose_backend(order, states) == expected
