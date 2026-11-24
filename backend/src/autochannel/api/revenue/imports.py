"""Importação do CSV do YouTube Studio, `POST /projects/{project_id}/revenue/imports` (F4-T11).

Multipart com um único arquivo `file`, até 5 MB, só `.csv` com tipo MIME conhecido. `dry_run=true`
devolve a prévia com as contagens reais e desfaz a gravação. Sem `dry_run`, grava e audita
`revenue.import` (sem o nome do arquivo, que vem do cliente).
"""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, Request, UploadFile
from pydantic import BaseModel

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.audit.service import audit_request
from autochannel.db.base import utcnow
from autochannel.domain.errors import DomainError
from autochannel.pipeline.revenue_import import (
    ACCEPTED_CONTENT_TYPES,
    MAX_CSV_BYTES,
    import_studio_csv,
)

# TODO(F4-T14): documentar a importação do CSV do Studio no manual (docs/manual/)
router = APIRouter(prefix="/projects/{project_id}/revenue", tags=["revenue"])
_READ_CHUNK = 64 * 1024


class RevenueImportOut(BaseModel):
    rows: int
    inserted: int
    updated: int
    unchanged: int
    ignored_columns: list[str]
    warnings: list[str]


async def _read_limited(file: UploadFile) -> bytes:
    data = bytearray()
    while chunk := await file.read(_READ_CHUNK):
        data.extend(chunk)
        if len(data) > MAX_CSV_BYTES:
            raise DomainError(
                code="import.file_too_large",
                title="Arquivo grande demais",
                status=413,
                errors=[{"field": "file", "message": "limite de 5 MB"}],
            )
    return bytes(data)


def _check_type(file: UploadFile) -> None:
    extension = Path(file.filename or "").suffix.lower()
    content_type = (file.content_type or "").lower()
    if extension != ".csv" or content_type not in ACCEPTED_CONTENT_TYPES:
        raise DomainError(
            code="import.invalid_file_type",
            title="Tipo de arquivo não aceito",
            status=422,
            errors=[{"field": "file", "message": "envie um CSV exportado do YouTube Studio"}],
        )


@router.post("/imports", response_model=RevenueImportOut)
async def import_revenue_csv(
    request: Request,
    file: Annotated[UploadFile, File()],
    session: SessionDep,
    context: ProjectContextDep,
    dry_run: bool = False,
) -> RevenueImportOut:
    _check_type(file)
    raw = await _read_limited(file)
    now = utcnow()
    result = await import_studio_csv(session, context.project_id, raw, now=now)
    if dry_run:
        await session.rollback()
    else:
        await audit_request(
            session,
            request,
            action="revenue.import",
            entity="revenue_entries",
            entity_id=None,
            project_id=context.project_id,
            after={
                "rows": result.rows,
                "inserted": result.inserted,
                "updated": result.updated,
                "unchanged": result.unchanged,
            },
        )
        await session.commit()
    return RevenueImportOut(
        rows=result.rows,
        inserted=result.inserted,
        updated=result.updated,
        unchanged=result.unchanged,
        ignored_columns=result.ignored_columns,
        warnings=result.warnings,
    )
