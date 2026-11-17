"""Resolução em camadas: sistema -> global -> projeto -> produção, campo a campo (função pura)."""

from dataclasses import dataclass, field
from typing import Any

from autochannel.domain.errors import DomainError
from autochannel.settings.registry import NamespaceSpec, Scope

LAYER_ORDER: tuple[Scope, ...] = (Scope.GLOBAL, Scope.PROJECT, Scope.PRODUCTION)


@dataclass(frozen=True)
class ResolvedSettings:
    values: dict[str, Any]
    origins: dict[str, str] = field(default_factory=dict)


def resolve(spec: NamespaceSpec, layers: dict[Scope, dict[str, Any]]) -> ResolvedSettings:
    """Camadas posteriores vencem, campo a campo. Campo fora do modelo é erro (não é ignorado)."""
    known = set(spec.model.model_fields)
    values: dict[str, Any] = spec.model().model_dump()
    origins: dict[str, str] = dict.fromkeys(values, "system")

    for scope in LAYER_ORDER:
        for name, value in (layers.get(scope) or {}).items():
            if name not in known:
                raise DomainError(
                    code="setting.unknown_field",
                    title="Campo desconhecido",
                    status=422,
                    detail=f"{spec.name}.{name} não existe.",
                )
            values[name] = value
            origins[name] = scope.value

    # Valida o resultado final com o modelo (tipos e valores).
    values = spec.model.model_validate(values).model_dump()
    return ResolvedSettings(values=values, origins=origins)
