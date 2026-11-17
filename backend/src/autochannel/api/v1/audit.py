"""Consulta da auditoria: `GET /api/v1/audit-logs` (paginada por cursor, só leitura)."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import and_, or_, select

from autochannel.api.deps import SessionDep
from autochannel.api.pagination import (
    CursorValue,
    Page,
    PageParams,
    decode_cursor,
    encode_cursor,
    get_page_params,
)
from autochannel.db.models.audit_log import AuditLog

router = APIRouter(prefix="/audit-logs", tags=["audit"])


class AuditLogOut(BaseModel):
    id: uuid.UUID
    actor_type: str
    actor_id: str | None
    project_id: uuid.UUID | None
    action: str
    entity: str
    entity_id: str | None
    before: Any
    after: Any
    ip: str | None
    at: datetime


@router.get("", response_model=Page[AuditLogOut])
async def list_audit_logs(
    session: SessionDep,
    page: Annotated[PageParams, Depends(get_page_params)],
    project_id: uuid.UUID | None = None,
    action: Annotated[str | None, Query(max_length=64)] = None,
) -> Page[AuditLogOut]:
    statement = select(AuditLog)
    if project_id is not None:
        statement = statement.where(AuditLog.project_id == project_id)
    if action is not None:
        statement = statement.where(AuditLog.action == action)
    if page.cursor is not None:
        at_raw, id_raw = decode_cursor(page.cursor)
        last_at = datetime.fromisoformat(str(at_raw))
        last_id = uuid.UUID(str(id_raw))
        statement = statement.where(
            or_(
                AuditLog.at > last_at,
                and_(AuditLog.at == last_at, AuditLog.id > last_id),
            )
        )
    statement = statement.order_by(AuditLog.at, AuditLog.id).limit(page.limit + 1)
    rows = list((await session.execute(statement)).scalars().all())

    has_more = len(rows) > page.limit
    items = rows[: page.limit]
    next_cursor = None
    if has_more and items:
        last = items[-1]
        values: list[CursorValue] = [last.at.isoformat(), str(last.id)]
        next_cursor = encode_cursor(values)
    return Page[AuditLogOut](
        items=[AuditLogOut.model_validate(row, from_attributes=True) for row in items],
        next_cursor=next_cursor,
    )
