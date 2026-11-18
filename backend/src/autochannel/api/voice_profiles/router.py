"""Perfis de voz do projeto. Só um é padrão: marcar outro desmarca o anterior na mesma transação."""

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.db.base import utcnow
from autochannel.db.models.voice_profile import VoiceProfile
from autochannel.domain.errors import DomainError

router = APIRouter(prefix="/projects/{project_id}/voice-profiles", tags=["voice-profiles"])


class VoiceProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    provider: Literal["edge", "piper", "fake"]
    voice_id: str = Field(min_length=1, max_length=120)
    language: str = Field(default="pt-BR", max_length=10)
    rate: float = Field(default=1.0, ge=0.5, le=2.0)
    pitch: float = Field(default=0.0, ge=-20.0, le=20.0)
    style: str = Field(default="", max_length=40)
    is_default: bool = False


class VoiceProfilePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    voice_id: str | None = Field(default=None, min_length=1, max_length=120)
    language: str | None = Field(default=None, max_length=10)
    rate: float | None = Field(default=None, ge=0.5, le=2.0)
    pitch: float | None = Field(default=None, ge=-20.0, le=20.0)
    style: str | None = Field(default=None, max_length=40)
    is_default: bool | None = None


def _out(row: VoiceProfile) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "name": row.name,
        "provider": row.provider,
        "voice_id": row.voice_id,
        "language": row.language,
        "rate": row.rate,
        "pitch": row.pitch,
        "style": row.style,
        "is_default": row.is_default,
        "created_at": row.created_at.isoformat(),
    }


async def _clear_default(session: AsyncSession, project_id: uuid.UUID, keep: uuid.UUID) -> None:
    await session.execute(
        update(VoiceProfile)
        .where(
            VoiceProfile.project_id == project_id,
            VoiceProfile.is_default.is_(True),
            VoiceProfile.id != keep,
        )
        .values(is_default=False)
    )


async def _get_or_404(
    session: AsyncSession, project_id: uuid.UUID, profile_id: uuid.UUID
) -> VoiceProfile:
    row = await session.scalar(
        select(VoiceProfile).where(
            VoiceProfile.id == profile_id, VoiceProfile.project_id == project_id
        )
    )
    if row is None:
        raise DomainError(
            code="voice_profile.not_found", title="Perfil de voz não encontrado", status=404
        )
    return row


@router.get("")
async def list_profiles(session: SessionDep, context: ProjectContextDep) -> list[dict[str, Any]]:
    rows = await session.scalars(
        select(VoiceProfile)
        .where(VoiceProfile.project_id == context.project_id)
        .order_by(VoiceProfile.created_at)
    )
    return [_out(row) for row in rows]


@router.post("", status_code=201)
async def create_profile(
    body: VoiceProfileIn, session: SessionDep, context: ProjectContextDep
) -> dict[str, Any]:
    now = utcnow()
    row = VoiceProfile(
        project_id=context.project_id,
        name=body.name,
        provider=body.provider,
        voice_id=body.voice_id,
        language=body.language,
        rate=body.rate,
        pitch=body.pitch,
        style=body.style,
        is_default=body.is_default,
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    await session.flush()
    if body.is_default:
        await _clear_default(session, context.project_id, row.id)
    return _out(row)


@router.patch("/{profile_id}")
async def update_profile(
    profile_id: uuid.UUID,
    body: VoiceProfilePatch,
    session: SessionDep,
    context: ProjectContextDep,
) -> dict[str, Any]:
    row = await _get_or_404(session, context.project_id, profile_id)
    # `null` explícito em campo obrigatório seria erro de banco (500): ignora, como se ausente.
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    for field, value in changes.items():
        if field == "is_default":
            continue
        setattr(row, field, value)
    row.updated_at = utcnow()
    if changes.get("is_default"):
        row.is_default = True
        await session.flush()
        await _clear_default(session, context.project_id, row.id)
    elif "is_default" in changes:
        row.is_default = False
    await session.flush()
    return _out(row)


@router.delete("/{profile_id}", status_code=204)
async def delete_profile(
    profile_id: uuid.UUID, session: SessionDep, context: ProjectContextDep
) -> Response:
    row = await _get_or_404(session, context.project_id, profile_id)
    await session.delete(row)
    await session.flush()
    return Response(status_code=204)
