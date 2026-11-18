"""Renderização de templates Jinja. Variável faltando é erro, nunca texto vazio em silêncio."""

from collections.abc import Mapping
from typing import Any

from jinja2 import Environment, StrictUndefined, UndefinedError

from autochannel.domain.errors import DomainError

# Prompts são texto puro, não HTML: sem escape de HTML de propósito.
_ENV = Environment(undefined=StrictUndefined, autoescape=False, keep_trailing_newline=True)  # noqa: S701


def render(template: str, variables: Mapping[str, Any]) -> str:
    try:
        return _ENV.from_string(template).render(**variables)
    except UndefinedError as error:
        raise DomainError(
            code="prompt.missing_variable",
            title="Variável do prompt sem valor",
            status=422,
            detail=str(error),
        ) from error
