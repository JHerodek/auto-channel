"""Ordem de `RENDER_BACKENDS` (F6-T03b): valores válidos e erros de configuração."""

import pytest

from autochannel.domain.errors import DomainError
from autochannel.render.backends.routing import excluded_for_route, parse_order


def test_order_keeps_the_configured_sequence() -> None:
    assert parse_order("agent, lambda ,inline", "hybrid") == ["agent", "lambda", "inline"]


@pytest.mark.parametrize(("raw", "profile"), [("gpu,inline", "hybrid"), (" , ", "hybrid")])
def test_unknown_or_empty_order_is_a_config_error(raw: str, profile: str) -> None:
    with pytest.raises(DomainError):
        parse_order(raw, profile)


def test_lambda_outside_hybrid_is_refused() -> None:
    with pytest.raises(DomainError) as error:
        parse_order("lambda,inline", "desktop")
    assert error.value.code == "render.lambda_needs_hybrid"


def test_inline_worker_only_takes_segments_when_its_route_is_inline() -> None:
    assert excluded_for_route("inline") == frozenset()
    assert excluded_for_route("lambda") == frozenset({"render.segment"})
    assert excluded_for_route("agent") == frozenset({"render.segment"})
    assert excluded_for_route(None) == frozenset({"render.segment"})
