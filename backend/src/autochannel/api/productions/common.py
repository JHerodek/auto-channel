"""Busca de produção compartilhada pelas rotas de produções, roteiro, SEO e conformidade."""

import uuid

from autochannel.api.deps import SessionDep
from autochannel.db.models.production import Production
from autochannel.domain.errors import DomainError


async def get_production_or_404(
    session: SessionDep, project_id: uuid.UUID, production_id: uuid.UUID
) -> Production:
    row = await session.get(Production, production_id)
    if row is None or row.project_id != project_id:
        raise DomainError(code="production.not_found", title="Produção não encontrada", status=404)
    return row
