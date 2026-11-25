"""Renderização de templates Jinja. Variável faltando é erro, nunca texto vazio em silêncio."""

from collections.abc import Mapping
from typing import Any

from jinja2 import StrictUndefined, UndefinedError
from jinja2.exceptions import SecurityError, TemplateSyntaxError
from jinja2.sandbox import ImmutableSandboxedEnvironment

from autochannel.domain.errors import DomainError

# Prompts são texto puro, não HTML: sem escape de HTML de propósito. O ambiente é sandbox porque
# o texto do template pode conter trechos gerados por IA (diretrizes aprendidas, F4-T03).
_ENV = ImmutableSandboxedEnvironment(
    undefined=StrictUndefined, autoescape=False, keep_trailing_newline=True
)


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
    except (SecurityError, TemplateSyntaxError) as error:
        raise DomainError(
            code="prompt.invalid_template",
            title="Template do prompt inválido",
            status=422,
            detail=str(error),
        ) from error
