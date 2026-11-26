import pytest

from autochannel.render.backends.select import BackendState, choose_backend


def _state(name: str, available: bool, in_flight: int, limit: int) -> BackendState:
    return BackendState(name, available, in_flight, limit)


CASES: list[tuple[list[str], dict[str, BackendState], str | None]] = [
    (
        ["agent", "lambda", "inline"],
        {
            "agent": _state("agent", False, 0, 1),
            "lambda": _state("lambda", True, 5, 5),
            "inline": _state("inline", True, 0, 1),
        },
        "inline",
    ),
    (
        ["agent", "lambda", "inline"],
        {
            "agent": _state("agent", True, 0, 1),
            "lambda": _state("lambda", True, 0, 5),
            "inline": _state("inline", True, 0, 1),
        },
        "agent",
    ),
    (
        ["lambda", "inline"],
        {"lambda": _state("lambda", True, 4, 5), "inline": _state("inline", True, 0, 1)},
        "lambda",
    ),
    (
        ["agent", "lambda"],
        {"agent": _state("agent", False, 0, 1), "lambda": _state("lambda", False, 0, 5)},
        None,
    ),
    (["inline"], {"inline": _state("inline", True, 1, 1)}, None),
]


@pytest.mark.parametrize(("order", "states", "expected"), CASES)
def test_first_available_in_order(
    order: list[str], states: dict[str, BackendState], expected: str | None
) -> None:
    assert choose_backend(order, states) == expected
