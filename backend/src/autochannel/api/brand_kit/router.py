"""Brand kit do projeto: cores, diretrizes e logo (F1-T20, passo 1). Um por projeto."""

import re
import uuid
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.brand_kit import BrandKit
from autochannel.domain.errors import DomainError

router = APIRouter(prefix="/projects/{project_id}/brand-kit", tags=["brand-kit"])

COLOR_KEYS = frozenset({"primary", "text", "background"})
HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
DEFAULT_COLORS = {"primary": "#6c9bcf", "text": "#ffffff", "background": "#181a1e"}


class BrandKitIn(BaseModel):
    colors: dict[str, str] = Field(default_factory=lambda: dict(DEFAULT_COLORS))
    guidelines: str = Field(default="", max_length=4000)
    logo_asset_id: uuid.UUID | None = None

    @field_validator("colors")
    @classmethod
    def _colors_are_hex(cls, value: dict[str, str]) -> dict[str, str]:
        unknown = set(value) - COLOR_KEYS
        if unknown:
            raise ValueError(f"cores desconhecidas: {sorted(unknown)}")
        for key, color in value.items():
            if not HEX_COLOR.match(color):
                raise ValueError(f"cor inválida em '{key}': use #RRGGBB")
        return value


def _out(kit: BrandKit | None, logo_asset_id: uuid.UUID | None) -> dict[str, Any]:
    if kit is None:
        return {"colors": dict(DEFAULT_COLORS), "guidelines": "", "logo_asset_id": None}
    return {
        "colors": kit.colors,
        "guidelines": kit.guidelines,
        "logo_asset_id": str(logo_asset_id) if logo_asset_id else None,
    }


async def _current(session: SessionDep, project_id: uuid.UUID) -> BrandKit | None:
    return await session.scalar(select(BrandKit).where(BrandKit.project_id == project_id))


@router.get("")
async def get_brand_kit(session: SessionDep, context: ProjectContextDep) -> dict[str, Any]:
    kit = await _current(session, context.project_id)
    return _out(kit, kit.logo_asset_id if kit else None)


@router.put("")
async def put_brand_kit(
    body: BrandKitIn, session: SessionDep, context: ProjectContextDep, request: Request
) -> dict[str, Any]:
    if body.logo_asset_id is not None:
        logo = await session.get(Asset, body.logo_asset_id)
        if logo is None or logo.project_id != context.project_id:
            raise DomainError(code="asset.not_found", title="Logo não encontrado", status=404)
    kit = await _current(session, context.project_id)
    now = utcnow()
    merged = {**DEFAULT_COLORS, **body.colors}
    if kit is None:
        kit = BrandKit(project_id=context.project_id, created_at=now, updated_at=now)
        session.add(kit)
    kit.colors = merged
    kit.guidelines = body.guidelines
    kit.logo_asset_id = body.logo_asset_id
    kit.updated_at = now
    await session.flush()
    return _out(kit, kit.logo_asset_id)
