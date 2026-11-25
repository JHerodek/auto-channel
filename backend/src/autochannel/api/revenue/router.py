"""Lançamentos manuais de receita, `/projects/{project_id}/revenue/entries` (F4-T12, passo 2).

Afiliado, patrocínio, produto e associação entram como `source="manual"`, `is_estimated=false`.
O valor em USD sai da taxa informada pelo usuário (`pipeline/fx.py`), guardada com o lançamento.
Limitação conhecida: a chave única de `revenue_entries` inclui o fluxo e o dia, então só cabe um
lançamento manual por fluxo e dia (409); a revisão está em `docs/MODELO-DADOS.md`. O fluxo
`other` não é aceito à mão, porque no painel ele é o residual do YouTube (`pick_effective`).
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.oauth.youtube import begin_authorization
from autochannel.api.pagination import (
    Page,
    PageParams,
    decode_cursor,
    encode_cursor,
    get_page_params,
)
from autochannel.audit.service import audit_request
from autochannel.db.base import utcnow
from autochannel.db.models.monetization_link import MonetizationLink
from autochannel.db.models.project import Project
from autochannel.db.models.publication import Publication
from autochannel.db.models.revenue_entry import RevenueEntry
from autochannel.domain.errors import DomainError
from autochannel.jobs.registry import today_in
from autochannel.pipeline.fx import to_usd
from autochannel.publishers.youtube.auth import REVENUE_SCOPES

router = APIRouter(prefix="/projects/{project_id}/revenue", tags=["revenue"])

MANUAL_SOURCE = "manual"
_QUANT = Decimal("0.0001")
MANUAL_STREAMS = ("affiliate", "sponsorship", "digital_product", "memberships")
_MANUAL_STREAM_TEXT = "afiliado, patrocínio, produto digital ou associação"
_OTHER_NOT_ALLOWED = (
    "o fluxo 'outros' é calculado pelo YouTube; lance como afiliado, patrocínio, "
    "produto digital ou associação"
)


class EntryIn(BaseModel):
    stream: str = Field(min_length=1, max_length=32)
    occurred_on: date
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=4)
    currency: str = Field(min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$")
    fx_rate: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=4)
    monetization_link_id: uuid.UUID | None = None
    publication_id: uuid.UUID | None = None
    note: str = Field(default="", max_length=500)

    @field_validator("stream")
    @classmethod
    def _stream(cls, value: str) -> str:
        if value == "other":
            raise ValueError(_OTHER_NOT_ALLOWED)
        if value not in MANUAL_STREAMS:
            raise ValueError(f"fluxo inválido; use {_MANUAL_STREAM_TEXT}")
        return value

    @field_validator("currency")
    @classmethod
    def _currency(cls, value: str) -> str:
        return value.upper()

    @field_validator("amount", "fx_rate")
    @classmethod
    def _four_places(cls, value: Decimal | None) -> Decimal | None:
        return None if value is None else value.quantize(_QUANT)

    @field_validator("note")
    @classmethod
    def _note(cls, value: str) -> str:
        return value.strip()


class EntryPatch(BaseModel):
    """Campos enviados substituem os atuais. `fx_rate`, o link e o vídeo aceitam `null`."""

    stream: str | None = Field(default=None, min_length=1, max_length=32)
    occurred_on: date | None = None
    amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=4)
    currency: str | None = Field(default=None, min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$")
    fx_rate: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=4)
    monetization_link_id: uuid.UUID | None = None
    publication_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=500)


class EntryOut(BaseModel):
    id: uuid.UUID
    source: str
    stream: str
    occurred_on: date
    amount: Decimal
    currency: str
    amount_usd: Decimal | None
    fx_rate: Decimal | None
    is_estimated: bool
    monetization_link_id: uuid.UUID | None
    publication_id: uuid.UUID | None
    note: str
    created_at: datetime


def _entry_out(row: RevenueEntry) -> EntryOut:
    return EntryOut(
        id=row.id,
        source=row.source,
        stream=row.stream,
        occurred_on=row.occurred_on,
        amount=row.amount,
        currency=row.currency,
        amount_usd=row.amount_usd,
        fx_rate=row.fx_rate,
        is_estimated=row.is_estimated,
        monetization_link_id=row.monetization_link_id,
        publication_id=row.publication_id,
        note=row.note,
        created_at=row.created_at,
    )


async def _check_references(
    session: AsyncSession,
    project_id: uuid.UUID,
    link_id: uuid.UUID | None,
    publication_id: uuid.UUID | None,
) -> None:
    """Link e vídeo precisam existir e ser do mesmo projeto (isolamento por projeto)."""
    if link_id is not None:
        link = await session.scalar(
            select(MonetizationLink.id).where(
                MonetizationLink.id == link_id, MonetizationLink.project_id == project_id
            )
        )
        if link is None:
            raise DomainError(
                code="revenue.link_not_found", title="Link não encontrado", status=404
            )
    if publication_id is not None:
        publication = await session.scalar(
            select(Publication.id).where(
                Publication.id == publication_id, Publication.project_id == project_id
            )
        )
        if publication is None:
            raise DomainError(
                code="revenue.publication_not_found", title="Vídeo não encontrado", status=404
            )


async def _check_unique_slot(
    session: AsyncSession,
    project_id: uuid.UUID,
    data: EntryIn,
    *,
    ignore_id: uuid.UUID | None,
) -> None:
    """Uma linha manual por (fluxo, dia, vídeo). `publication_id` nulo usa `IS NULL`."""
    publication_clause = (
        RevenueEntry.publication_id.is_(None)
        if data.publication_id is None
        else RevenueEntry.publication_id == data.publication_id
    )
    statement = select(RevenueEntry.id).where(
        RevenueEntry.project_id == project_id,
        RevenueEntry.source == MANUAL_SOURCE,
        RevenueEntry.stream == data.stream,
        RevenueEntry.occurred_on == data.occurred_on,
        publication_clause,
    )
    if ignore_id is not None:
        statement = statement.where(RevenueEntry.id != ignore_id)
    if await session.scalar(statement) is not None:
        raise DomainError(
            code="revenue.entry_exists",
            title="Lançamento duplicado",
            status=409,
            detail="já existe lançamento deste fluxo neste dia; edite-o",
        )


def _check_not_future(data: EntryIn, today: date) -> None:
    if data.occurred_on > today:
        raise DomainError(
            code="revenue.date_in_future",
            title="Data no futuro",
            status=422,
            errors=[{"field": "occurred_on", "message": "a data não pode ser futura"}],
        )


def _usd_for(data: EntryIn) -> tuple[Decimal, Decimal | None]:
    """Devolve (`amount_usd`, `fx_rate` gravada). Para USD a taxa não é guardada."""
    if data.currency == "USD":
        return to_usd(data.amount, "USD", None), None
    return to_usd(data.amount, data.currency, data.fx_rate), data.fx_rate


async def _project_today(session: AsyncSession, project_id: uuid.UUID, now: datetime) -> date:
    project = await session.get(Project, project_id)
    timezone = project.timezone if project is not None else "UTC"
    return today_in(timezone, now)


async def _get_manual_entry(
    session: AsyncSession, project_id: uuid.UUID, entry_id: uuid.UUID
) -> RevenueEntry:
    row = await session.scalar(
        select(RevenueEntry).where(
            RevenueEntry.id == entry_id, RevenueEntry.project_id == project_id
        )
    )
    if row is None:
        raise DomainError(
            code="revenue.entry_not_found", title="Lançamento não encontrado", status=404
        )
    if row.source != MANUAL_SOURCE:
        raise DomainError(
            code="revenue.not_editable",
            title="Lançamento importado",
            status=409,
            detail="só lançamentos manuais podem ser editados ou apagados",
        )
    return row


def _snapshot(row: RevenueEntry) -> dict[str, Any]:
    return {
        "stream": row.stream,
        "occurred_on": row.occurred_on.isoformat(),
        "amount": str(row.amount),
        "currency": row.currency,
        "amount_usd": None if row.amount_usd is None else str(row.amount_usd),
        "publication_id": None if row.publication_id is None else str(row.publication_id),
        "monetization_link_id": (
            None if row.monetization_link_id is None else str(row.monetization_link_id)
        ),
    }


def _decode_entry_cursor(cursor: str) -> tuple[date, datetime, uuid.UUID]:
    """Cursor `[dia, criado_em, id]`; valor malformado vira 400, nunca 500."""
    values = decode_cursor(cursor)
    try:
        if len(values) != 3:
            raise ValueError("tamanho")
        return (
            date.fromisoformat(str(values[0])),
            datetime.fromisoformat(str(values[1])),
            uuid.UUID(str(values[2])),
        )
    except (ValueError, TypeError) as exc:
        raise DomainError(
            code="pagination.invalid_cursor", title="Cursor de paginação inválido", status=400
        ) from exc


@router.get("/entries", response_model=Page[EntryOut])
async def list_entries(
    session: SessionDep,
    context: ProjectContextDep,
    page: Annotated[PageParams, Depends(get_page_params)],
    source: Annotated[str | None, Query(max_length=20)] = None,
) -> Page[EntryOut]:
    """Mais recentes primeiro; empate no dia por `created_at` e `id` (ordem estável)."""
    statement = select(RevenueEntry).where(RevenueEntry.project_id == context.project_id)
    if source is not None:
        statement = statement.where(RevenueEntry.source == source)
    if page.cursor is not None:
        day, created, last_id = _decode_entry_cursor(page.cursor)
        statement = statement.where(
            or_(
                RevenueEntry.occurred_on < day,
                and_(
                    RevenueEntry.occurred_on == day,
                    or_(
                        RevenueEntry.created_at > created,
                        and_(RevenueEntry.created_at == created, RevenueEntry.id > last_id),
                    ),
                ),
            )
        )
    rows = list(
        (
            await session.scalars(
                statement.order_by(
                    RevenueEntry.occurred_on.desc(), RevenueEntry.created_at, RevenueEntry.id
                ).limit(page.limit + 1)
            )
        ).all()
    )
    more = len(rows) > page.limit
    rows = rows[: page.limit]
    next_cursor = None
    if more and rows:
        last = rows[-1]
        next_cursor = encode_cursor(
            [last.occurred_on.isoformat(), last.created_at.isoformat(), str(last.id)]
        )
    return Page(items=[_entry_out(row) for row in rows], next_cursor=next_cursor)


@router.post("/entries", status_code=201, response_model=EntryOut)
async def create_entry(
    body: EntryIn,
    request: Request,
    session: SessionDep,
    context: ProjectContextDep,
) -> EntryOut:
    now = utcnow()
    _check_not_future(body, await _project_today(session, context.project_id, now))
    await _check_references(
        session, context.project_id, body.monetization_link_id, body.publication_id
    )
    await _check_unique_slot(session, context.project_id, body, ignore_id=None)
    amount_usd, fx_rate = _usd_for(body)
    row = RevenueEntry(
        project_id=context.project_id,
        source=MANUAL_SOURCE,
        stream=body.stream,
        platform=None,
        publication_id=body.publication_id,
        monetization_link_id=body.monetization_link_id,
        occurred_on=body.occurred_on,
        amount=body.amount,
        currency=body.currency,
        amount_usd=amount_usd,
        fx_rate=fx_rate,
        is_estimated=False,
        metrics=None,
        note=body.note,
        imported_at=now,
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    await session.flush()
    await audit_request(
        session,
        request,
        action="revenue.entry_create",
        entity="revenue_entries",
        entity_id=str(row.id),
        project_id=context.project_id,
        after=_snapshot(row),
    )
    await session.commit()
    return _entry_out(row)


@router.patch("/entries/{entry_id}", response_model=EntryOut)
async def update_entry(
    entry_id: uuid.UUID,
    body: EntryPatch,
    request: Request,
    session: SessionDep,
    context: ProjectContextDep,
) -> EntryOut:
    row = await _get_manual_entry(session, context.project_id, entry_id)
    before = _snapshot(row)
    # Mescla os campos atuais com o envio e valida o conjunto final, como na criação.
    current = {
        "stream": row.stream,
        "occurred_on": row.occurred_on,
        "amount": row.amount,
        "currency": row.currency,
        "fx_rate": row.fx_rate,
        "monetization_link_id": row.monetization_link_id,
        "publication_id": row.publication_id,
        "note": row.note,
    }
    current.update(body.model_dump(exclude_unset=True))
    data = EntryIn.model_validate(current)
    _check_not_future(data, await _project_today(session, context.project_id, utcnow()))
    await _check_references(
        session, context.project_id, data.monetization_link_id, data.publication_id
    )
    await _check_unique_slot(session, context.project_id, data, ignore_id=row.id)
    amount_usd, fx_rate = _usd_for(data)
    now = utcnow()
    row.stream = data.stream
    row.occurred_on = data.occurred_on
    row.amount = data.amount
    row.currency = data.currency
    row.amount_usd = amount_usd
    row.fx_rate = fx_rate
    row.monetization_link_id = data.monetization_link_id
    row.publication_id = data.publication_id
    row.note = data.note
    row.imported_at = now
    row.updated_at = now
    await session.flush()
    await audit_request(
        session,
        request,
        action="revenue.entry_update",
        entity="revenue_entries",
        entity_id=str(row.id),
        project_id=context.project_id,
        before=before,
        after=_snapshot(row),
    )
    await session.commit()
    return _entry_out(row)


@router.delete("/entries/{entry_id}", status_code=204)
async def delete_entry(
    entry_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    context: ProjectContextDep,
) -> Response:
    row = await _get_manual_entry(session, context.project_id, entry_id)
    before = _snapshot(row)
    await session.delete(row)
    await audit_request(
        session,
        request,
        action="revenue.entry_delete",
        entity="revenue_entries",
        entity_id=str(entry_id),
        project_id=context.project_id,
        before=before,
    )
    await session.commit()
    return Response(status_code=204)


@router.post("/actions/enable")
async def enable_revenue(
    session: SessionDep, context: ProjectContextDep, request: Request
) -> dict[str, Any]:
    """Ativa o painel de receita: devolve a URL de consentimento com o escopo monetário.

    Autorização incremental: `include_granted_scopes` faz o Google somar o monetário aos escopos
    já concedidos. A conexão inicial não pede esse escopo.
    """
    return await begin_authorization(
        session,
        request,
        context.project_id,
        scopes=REVENUE_SCOPES,
        include_granted_scopes=True,
    )
