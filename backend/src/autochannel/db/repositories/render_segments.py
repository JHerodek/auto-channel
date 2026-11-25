"""Acesso a `render_segments` para o cache incremental (F3-T02). Só SQLAlchemy."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.asset import Asset
from autochannel.db.models.render_segment import RenderSegment


async def known_segment_assets(
    session: AsyncSession, project_id: uuid.UUID
) -> dict[str, uuid.UUID]:
    """Hash -> asset de segmentos prontos do projeto. Asset apagado não conta como cache."""
    rows = await session.execute(
        select(RenderSegment.segment_hash, RenderSegment.asset_id)
        .join(
            Asset,
            (Asset.id == RenderSegment.asset_id) & (Asset.project_id == RenderSegment.project_id),
        )
        .where(
            RenderSegment.project_id == project_id,
            RenderSegment.status == "done",
            RenderSegment.asset_id.is_not(None),
        )
    )
    known: dict[str, uuid.UUID] = {}
    for digest, asset_id in rows.all():
        if asset_id is not None:
            known.setdefault(digest, asset_id)
    return known
