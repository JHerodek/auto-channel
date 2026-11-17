"""Preferências do usuário local único (`/api/v1/me`, ADR-012): nome, tema e idioma."""

from typing import Annotated, Literal

from fastapi import APIRouter, Request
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


class MePatch(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=120)] = None
    theme: Literal["light", "dark", "system"] | None = None
    locale: Annotated[str | None, Field(min_length=2, max_length=10)] = None
    auto_lock_minutes: Annotated[int | None, Field(ge=5, le=480)] = None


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
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    before = {field: getattr(user, field) for field in changes}
    for field, value in changes.items():
        setattr(user, field, value)
    await session.flush()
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
