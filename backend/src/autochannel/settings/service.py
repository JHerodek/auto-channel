"""Persistência das camadas de configuração e resolução para um projeto ou produção."""

import uuid
from decimal import Decimal
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from autochannel.db.models.budget import Budget
from autochannel.db.models.project import Project
from autochannel.db.models.setting import Setting
from autochannel.domain.errors import DomainError
from autochannel.settings.registry import REGISTRY, NamespaceSpec, Scope
from autochannel.settings.resolver import ResolvedSettings, resolve


def get_spec(namespace: str) -> NamespaceSpec:
    spec = REGISTRY.get(namespace)
    if spec is None:
        raise DomainError(
            code="setting.unknown_namespace",
            title="Namespace de configuração desconhecido",
            status=404,
        )
    return spec


def ensure_scope(namespace: str, scope: Scope) -> None:
    """422 se o namespace não aceita camada neste escopo (usado também na leitura)."""
    _check_scope(get_spec(namespace), scope)


def _check_scope(spec: NamespaceSpec, scope: Scope) -> None:
    if scope not in spec.scopes:
        raise DomainError(
            code="setting.scope_not_allowed",
            title="Escopo não aceito para este namespace",
            status=422,
            detail=f"{spec.name} não aceita o escopo {scope.value}.",
        )


def _scope_filter(scope: Scope, scope_id: uuid.UUID | None) -> ColumnElement[bool]:
    """No global o escopo_id é nulo: a consulta usa IS NULL, nunca `= NULL`."""
    if scope is Scope.GLOBAL or scope_id is None:
        return Setting.scope_id.is_(None)
    return Setting.scope_id == scope_id


def _validate_partial(spec: NamespaceSpec, value: dict[str, Any]) -> None:
    known = set(spec.model.model_fields)
    unknown = set(value) - known
    if unknown:
        raise DomainError(
            code="setting.unknown_field",
            title="Campo desconhecido",
            status=422,
            detail=f"{spec.name}: {', '.join(sorted(unknown))} não existe.",
            errors=[{"field": name, "message": "campo não existe"} for name in sorted(unknown)],
        )
    try:
        spec.model.model_validate({**spec.model().model_dump(), **value})
    except ValidationError as exc:
        raise DomainError(
            code="setting.invalid_value",
            title="Valor inválido",
            status=422,
            detail=str(exc.errors()[0].get("msg", "valor inválido")),
            errors=[
                {
                    "field": ".".join(str(part) for part in err.get("loc", ())),
                    "message": str(err.get("msg", "valor inválido")),
                }
                for err in exc.errors()
            ],
        ) from exc


class SettingsService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def row(self, scope: Scope, scope_id: uuid.UUID | None, namespace: str) -> Setting | None:
        statement = select(Setting).where(
            Setting.scope_type == scope.value,
            _scope_filter(scope, scope_id),
            Setting.namespace == namespace,
        )
        return (await self._session.execute(statement)).scalar_one_or_none()

    async def get_layer(
        self, scope: Scope, scope_id: uuid.UUID | None, namespace: str
    ) -> dict[str, Any] | None:
        spec = get_spec(namespace)
        _check_scope(spec, scope)
        row = await self.row(scope, scope_id, namespace)
        return None if row is None else dict(row.value)

    async def put_layer(
        self,
        scope: Scope,
        scope_id: uuid.UUID | None,
        namespace: str,
        value: dict[str, Any],
        updated_by: str | None = None,
    ) -> Setting:
        """Substitui a camada inteira. Campos ausentes voltam a herdar da camada de cima."""
        spec = get_spec(namespace)
        _check_scope(spec, scope)
        _validate_partial(spec, value)
        row = await self.row(scope, scope_id, namespace)
        if row is None:
            row = Setting(
                scope_type=scope.value,
                scope_id=None if scope is Scope.GLOBAL else scope_id,
                namespace=namespace,
                value=dict(value),
                version=1,
                updated_by=updated_by,
            )
            self._session.add(row)
        else:
            row.value = dict(value)
            row.version = row.version + 1
            row.updated_by = updated_by
        await self._session.flush()
        if namespace == "video_gen":
            await self._mirror_veo_budget(scope, scope_id, value)
        return row

    async def _mirror_veo_budget(
        self, scope: Scope, scope_id: uuid.UUID | None, value: dict[str, Any]
    ) -> None:
        """Espelha `veo.monthly_cap_usd` num orçamento mensal do provedor `veo` (F3-T23, passo 2).

        Projeto: o orçamento desse projeto. Global: o orçamento de todos os projetos.
        """
        veo = value.get("veo")
        if scope is Scope.PRODUCTION or not isinstance(veo, dict) or "monthly_cap_usd" not in veo:
            return
        limit = Decimal(str(veo["monthly_cap_usd"]))
        if scope is Scope.PROJECT:
            project_ids = [scope_id] if scope_id is not None else []
        else:
            # o teto do projeto vence o global: projetos com teto próprio não são tocados
            own_cap = {
                row.scope_id
                for row in await self._session.scalars(
                    select(Setting).where(
                        Setting.scope_type == Scope.PROJECT.value, Setting.namespace == "video_gen"
                    )
                )
                if isinstance(row.value.get("veo"), dict)
                and "monthly_cap_usd" in row.value["veo"]
            }
            project_ids = [
                pid for pid in await self._session.scalars(select(Project.id)) if pid not in own_cap
            ]
        for project_id in project_ids:
            budget = await self._session.scalar(
                select(Budget).where(
                    Budget.project_id == project_id,
                    Budget.provider == "veo",
                    Budget.period == "monthly",
                )
            )
            if budget is None:
                self._session.add(
                    Budget(
                        project_id=project_id,
                        provider="veo",
                        period="monthly",
                        limit_usd=limit,
                        alert_pct=80,
                        on_exceed="block_paid",
                        is_active=True,
                    )
                )
            else:
                budget.limit_usd = limit
        await self._session.flush()

    async def delete_layer(self, scope: Scope, scope_id: uuid.UUID | None, namespace: str) -> None:
        spec = get_spec(namespace)
        _check_scope(spec, scope)
        row = await self.row(scope, scope_id, namespace)
        if row is not None:
            await self._session.delete(row)
            await self._session.flush()

    async def resolve_for(
        self,
        namespace: str,
        project_id: uuid.UUID | None = None,
        production_id: uuid.UUID | None = None,
    ) -> ResolvedSettings:
        spec = get_spec(namespace)
        layers: dict[Scope, dict[str, Any]] = {}
        candidates: list[tuple[Scope, uuid.UUID | None]] = [
            (Scope.GLOBAL, None),
            (Scope.PROJECT, project_id),
            (Scope.PRODUCTION, production_id),
        ]
        for scope, scope_id in candidates:
            if scope not in spec.scopes or (scope is not Scope.GLOBAL and scope_id is None):
                continue
            layer = await self.get_layer(scope, scope_id, namespace)
            if layer is not None:
                layers[scope] = layer
        return resolve(spec, layers)
