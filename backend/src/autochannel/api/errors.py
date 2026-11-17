"""Erros da API no formato RFC 9457 (application/problem+json)."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from autochannel.domain.errors import DomainError
from autochannel.secrets.errors import SecretsError

PROBLEM_MEDIA_TYPE = "application/problem+json"


def problem_json(
    instance: str,
    status: int,
    title: str,
    code: str,
    detail: str | None = None,
    errors: list[dict[str, str]] | None = None,
    retry_after: int | None = None,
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
    headers = {"Retry-After": str(retry_after)} if retry_after is not None else None
    return JSONResponse(
        content=body, status_code=status, media_type=PROBLEM_MEDIA_TYPE, headers=headers
    )


def problem_response(
    request: Request,
    status: int,
    title: str,
    code: str,
    detail: str | None = None,
    errors: list[dict[str, str]] | None = None,
    retry_after: int | None = None,
) -> JSONResponse:
    return problem_json(request.url.path, status, title, code, detail, errors, retry_after)


def _secrets_title(code: str) -> str:
    """Título que diz a causa e a ação, já que a UI mostra só o título (nunca o detalhe cru)."""
    if code == "secrets.missing_master_key":
        return "Chave mestra não configurada. Defina APP_MASTER_KEY no arquivo .env."
    return "Chave mestra inválida. Confira APP_MASTER_KEY no arquivo .env."


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _handle_domain_error(request: Request, exc: DomainError) -> JSONResponse:
        return problem_response(
            request,
            status=exc.status,
            title=exc.title,
            code=exc.code,
            detail=exc.detail,
            errors=exc.errors,
            retry_after=exc.retry_after,
        )

    @app.exception_handler(SecretsError)
    async def _handle_secrets_error(request: Request, exc: SecretsError) -> JSONResponse:
        # Mensagens de SecretsError nunca contêm o segredo (ver secrets/errors.py).
        is_config = exc.code in {"secrets.missing_master_key", "secrets.invalid_master_key"}
        return problem_response(
            request,
            status=503 if is_config else 500,
            title=_secrets_title(exc.code) if is_config else "Falha ao decifrar",
            code=exc.code,
            detail=exc.message,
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
