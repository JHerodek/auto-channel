"""Erros da API no formato RFC 9457 (application/problem+json)."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from autochannel.domain.errors import DomainError

PROBLEM_MEDIA_TYPE = "application/problem+json"


def problem_json(
    instance: str,
    status: int,
    title: str,
    code: str,
    detail: str | None = None,
    errors: list[dict[str, str]] | None = None,
) -> JSONResponse:
    """Problem Details a partir do caminho (usável fora de uma rota, p.ex. no middleware)."""
    body: dict[str, Any] = {
        "type": "about:blank",
        "title": title,
        "status": status,
        "detail": detail,
        "instance": instance,
        "code": code,
        "errors": errors or [],
    }
    return JSONResponse(content=body, status_code=status, media_type=PROBLEM_MEDIA_TYPE)


def problem_response(
    request: Request,
    status: int,
    title: str,
    code: str,
    detail: str | None = None,
    errors: list[dict[str, str]] | None = None,
) -> JSONResponse:
    return problem_json(request.url.path, status, title, code, detail, errors)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _handle_domain_error(request: Request, exc: DomainError) -> JSONResponse:
        return problem_response(
            request,
            status=exc.status,
            title=exc.title,
            code=exc.code,
            detail=exc.detail,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else None
        return problem_response(
            request,
            status=exc.status_code,
            title=detail or "Erro HTTP",
            code=f"http.{exc.status_code}",
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = [
            {
                "field": ".".join(str(part) for part in error["loc"]),
                "message": str(error["msg"]),
            }
            for error in exc.errors()
        ]
        return problem_response(
            request,
            status=422,
            title="Dados inválidos",
            code="validation.failed",
            errors=errors,
        )
