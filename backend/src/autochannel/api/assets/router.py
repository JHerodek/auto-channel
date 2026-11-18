"""Conteúdo de um asset, sempre dentro do projeto da URL (isolamento, ARQUITETURA §4.7)."""

import uuid

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.db.models.asset import Asset
from autochannel.domain.errors import DomainError
from autochannel.storage.local import LocalStorage

router = APIRouter(prefix="/projects/{project_id}/assets", tags=["assets"])


@router.get("/{asset_id}/content")
async def get_asset_content(
    asset_id: uuid.UUID, session: SessionDep, context: ProjectContextDep, request: Request
) -> FileResponse:
    asset = await session.get(Asset, asset_id)
    if asset is None or asset.project_id != context.project_id:
        raise DomainError(code="asset.not_found", title="Asset não encontrado", status=404)
    path = LocalStorage(request.app.state.storage_root).local_path(asset.storage_key)
    if not path.is_file():
        raise DomainError(code="asset.missing_file", title="Arquivo do asset sumiu", status=404)
    return FileResponse(path, media_type=asset.mime)
