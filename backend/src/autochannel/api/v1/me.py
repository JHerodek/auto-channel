"""Preferências do usuário local único (`/api/v1/me`, ADR-012): nome, tema e idioma."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Request
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from autochannel.api.deps import SessionDep
from autochannel.audit.service import audit_request
from autochannel.db.models.user import User
from autochannel.domain.errors import DomainError

router = APIRouter(prefix="/me", tags=["me"])


class MeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    theme: Literal["light", "dark", "system"]
    locale: str
    auto_lock_minutes: int
    tour_completed_at: datetime | None = None
    help_seen: list[str] = Field(default_factory=list)


class MePatch(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=120)] = None
    theme: Literal["light", "dark", "system"] | None = None
    locale: Annotated[str | None, Field(min_length=2, max_length=10)] = None
    auto_lock_minutes: Annotated[int | None, Field(ge=5, le=480)] = None
    # Tour de primeiro uso: a data em que foi concluído (ou pulado). Refazer não apaga a data.
    tour_completed_at: datetime | None = None
    # Capítulos do manual que o usuário já abriu (ids de docs/manual).
    help_seen: Annotated[list[str] | None, Field(max_length=100)] = None


async def _singleton(session: SessionDep) -> User:
    user = (
        await session.execute(select(User).where(User.singleton.is_(True)))
    ).scalar_one_or_none()
    if user is None:
        raise DomainError(code="user.missing", title="Usuário local não encontrado", status=500)
    return user


@router.get("", response_model=MeOut)
async def get_me(session: SessionDep) -> User:
    return await _singleton(session)


@router.patch("", response_model=MeOut)
async def patch_me(body: MePatch, session: SessionDep, request: Request) -> User:
    user = await _singleton(session)
    # Valores Python para o banco; a auditoria recebe a versão JSON (datas viram texto ISO).
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    before = {field: jsonable_encoder(getattr(user, field)) for field in changes}
    for field, value in changes.items():
        setattr(user, field, value)
    await session.flush()
    changes = jsonable_encoder(changes)
    await audit_request(
        session,
        request,
        action="me.patch",
        entity="user",
        entity_id="local",
        before=before,
        after=changes,
    )
    return user
