"""Resolução do template ativo: o override do projeto vence o global; vence a maior versão ativa."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.prompt_template import PromptTemplate
from autochannel.domain.errors import DomainError


async def get_active_template(
    session: AsyncSession, kind: str, project_id: uuid.UUID
) -> PromptTemplate:
    for scope_type, scope_id in (("project", project_id), ("global", None)):
        statement = (
            select(PromptTemplate)
            .where(
                PromptTemplate.scope_type == scope_type,
                PromptTemplate.scope_id == scope_id
                if scope_id is not None
                else PromptTemplate.scope_id.is_(None),
                PromptTemplate.kind == kind,
                PromptTemplate.is_active.is_(True),
            )
            .order_by(PromptTemplate.version.desc())
            .limit(1)
        )
        template = (await session.execute(statement)).scalar_one_or_none()
        if template is not None:
            return template
    raise DomainError(
        code="prompt.not_found",
        title="Prompt não encontrado",
        status=404,
        detail=f"Nenhum template ativo para '{kind}'.",
    )
