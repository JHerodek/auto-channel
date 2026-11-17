"""Sessão da API local: troca o token da instância por um cookie HttpOnly (ADR-012)."""

import hmac

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from autochannel.api.security import COOKIE_NAME
from autochannel.domain.errors import DomainError

router = APIRouter(prefix="/session", tags=["sessão"])


class BootstrapIn(BaseModel):
    token: str


@router.post("/bootstrap", status_code=204)
async def bootstrap(body: BootstrapIn, request: Request, response: Response) -> None:
    expected = request.app.state.security.token
    if not hmac.compare_digest(body.token.encode(), expected.encode()):
        raise DomainError(
            code="security.invalid_token",
            title="Token inválido",
            status=401,
        )
    response.set_cookie(
        key=COOKIE_NAME,
        value=expected,
        httponly=True,
        samesite="strict",
        path="/",
    )
