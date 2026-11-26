"""Importação do CSV do YouTube Studio, `POST /projects/{project_id}/revenue/imports` (F4-T11).

Multipart com um único arquivo `file`, até 5 MB, só `.csv` com tipo MIME conhecido. `dry_run=true`
devolve a prévia com as contagens reais e desfaz a gravação. Sem `dry_run`, grava e audita
`revenue.import` (sem o nome do arquivo, que vem do cliente).
"""

from collections.abc import Callable, Coroutine
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, Request, Response, UploadFile
from fastapi.routing import APIRoute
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
from autochannel.settings.service import SettingsService

# O multipart tem cabeçalhos além do arquivo: margem de 1 MB sobre o limite do CSV.
MAX_BODY_BYTES = MAX_CSV_BYTES + 1024 * 1024
_READ_CHUNK = 64 * 1024


def _too_large() -> DomainError:
    return DomainError(
        code="import.file_too_large",
        title="Arquivo grande demais",
        status=413,
        errors=[{"field": "file", "message": "limite de 5 MB"}],
    )


class _BodyLimitedRoute(APIRoute):
    """Recusa `Content-Length` acima do limite antes de o FastAPI ler o multipart."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            declared = request.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
                raise _too_large()
            return await original(request)

        return handler


router = APIRouter(
    prefix="/projects/{project_id}/revenue", tags=["revenue"], route_class=_BodyLimitedRoute
)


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
            raise _too_large()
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
    fx_rate: Annotated[Decimal | None, Form(gt=0, max_digits=14, decimal_places=4)] = None,
    dry_run: bool = False,
) -> RevenueImportOut:
    _check_type(file)
    raw = await _read_limited(file)
    now = utcnow()
    settings = (await SettingsService(session).resolve_for("revenue", context.project_id)).values
    default_rate = settings.get("default_fx_rate")
    default_fx = (
        (str(settings["display_currency"]), Decimal(str(default_rate)))
        if default_rate is not None
        else None
    )
    result = await import_studio_csv(
        session, context.project_id, raw, now=now, fx_rate=fx_rate, default_fx=default_fx
    )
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
