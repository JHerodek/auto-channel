"""Paginação por cursor (api-conventions): `?limit=50&cursor=…` → `{items, next_cursor}`."""

import base64
import binascii
import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from fastapi import Query
from pydantic import BaseModel

from autochannel.domain.errors import DomainError

MAX_LIMIT = 200
DEFAULT_LIMIT = 50

CursorValue = str | int | float


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None


def encode_cursor(values: list[CursorValue]) -> str:
    raw = json.dumps(values, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(cursor: str) -> list[CursorValue]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        decoded = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
    except (binascii.Error, ValueError, UnicodeError) as exc:
        raise _invalid_cursor() from exc

    if not isinstance(decoded, list) or not all(
        isinstance(value, str | int | float) and not isinstance(value, bool) for value in decoded
    ):
        raise _invalid_cursor()
    return decoded


def decode_time_id_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    """Cursor `[instante ISO, uuid]` já validado: valor malformado vira 400, nunca 500."""
    values = decode_cursor(cursor)
    if len(values) != 2:
        raise _invalid_cursor()
    try:
        return datetime.fromisoformat(str(values[0])), uuid.UUID(str(values[1]))
    except (ValueError, TypeError) as exc:
        raise _invalid_cursor() from exc


def _invalid_cursor() -> DomainError:
    return DomainError(
        code="pagination.invalid_cursor",
        title="Cursor de paginação inválido",
        status=400,
    )


@dataclass(frozen=True)
class PageParams:
    limit: int
    cursor: str | None


def get_page_params(
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: str | None = None,
) -> PageParams:
    return PageParams(limit=limit, cursor=cursor)
