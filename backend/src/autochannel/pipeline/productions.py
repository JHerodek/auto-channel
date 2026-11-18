"""Serviço transacional da produção: aplica evento, enfileira jobs e audita numa transação.

O chamador faz o commit. A publicação `production.updated` no EventBus deve vir **depois** do
commit (`publish_updated`), para ninguém receber um evento de uma transação que não existe.
"""

import hashlib
import json
import uuid
from datetime import datetime
from typing import Any, cast

from sqlalchemy import update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.api.events import EventBus
from autochannel.audit.service import ActorType, record
from autochannel.db.models.production import Production
from autochannel.db.models.script import Script
from autochannel.domain.errors import DomainError
from autochannel.domain.production import (
    ProductionState,
    ProductionStatus,
    TransitionResult,
    transition,
)
from autochannel.jobs.queue import enqueue
from autochannel.jobs.types import Capability


def _input_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _idempotency_key(
    project_id: uuid.UUID, production_id: uuid.UUID, job_type: str, payload: dict[str, Any]
) -> str:
    return hashlib.sha256(
        f"{project_id}:{production_id}:{job_type}:{_input_hash(payload)}".encode()
    ).hexdigest()


async def apply_event(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    production_id: uuid.UUID,
    event: str,
    now: datetime,
    actor_type: ActorType = "user",
    actor_id: str | None = None,
    **ctx: Any,
) -> Production:
    row = await session.get(Production, production_id)
    if row is None or row.project_id != project_id:
        raise DomainError(code="production.not_found", title="Produção não encontrada", status=404)
    before_status = row.status
    state = ProductionState(
        status=ProductionStatus(row.status),
        failed_step=row.failed_step,
        status_before_archive=(
            ProductionStatus(row.status_before_archive) if row.status_before_archive else None
        ),
    )
    if event == "approve_script":
        await _assert_guardrails_allow(session, row)
    result = transition(state, event, now=now, **ctx)
    expected_updated_at = row.updated_at

    await _write_status(session, row, result, now, expected_updated_at)
    for job in result.jobs:
        payload = {**job.payload, "production_id": str(production_id)}
        await enqueue(
            session,
            job.type,
            payload,
            now=now,
            project_id=project_id,
            rate_key=job.rate_key,
            required_capability=Capability(job.capability),
            idempotency_key=_idempotency_key(project_id, production_id, job.type, payload),
        )
    await record(
        session,
        actor_type=actor_type,
        actor_id=actor_id,
        project_id=project_id,
        action=result.audit_action,
        entity="production",
        entity_id=str(production_id),
        now=now,
        before={"status": before_status},
        after={"status": result.new_status.value},
    )
    return row


async def _assert_guardrails_allow(session: AsyncSession, row: Production) -> None:
    """Aprovar o roteiro exige relatório de guardrails sem bloqueio (F1-T07).

    Relatório ainda não gerado também bloqueia: aprovar às cegas é o que o guardrail evita.
    """
    script = await session.get(Script, row.current_script_id) if row.current_script_id else None
    if script is None:
        raise DomainError(
            code="script.not_found",
            title="Ainda não há roteiro",
            status=409,
            detail="Gere o roteiro antes de aprovar.",
        )
    report = script.guardrail_report
    if report is None:
        raise DomainError(
            code="guardrails.pending",
            title="Relatório de guardrails pendente",
            status=409,
            detail="Aguarde a verificação do roteiro.",
        )
    if report.get("severity") == "blocking":
        findings = [
            {
                "field": "script"
                if item.get("scene_position") is None
                else f"scenes[{item['scene_position']}]",
                "message": f"{item['rule']}: {item['suggestion']}",
            }
            for item in report.get("findings", [])
            if item.get("severity") == "blocking"
        ]
        raise DomainError(
            code="guardrails.blocking",
            title="Roteiro com problemas bloqueantes",
            status=409,
            detail="Corrija os trechos indicados e reexecute a verificação.",
            errors=findings,
        )


async def _write_status(
    session: AsyncSession,
    row: Production,
    result: TransitionResult,
    now: datetime,
    expected_updated_at: datetime,
) -> None:
    values: dict[str, Any] = {
        "status": result.new_status.value,
        "failed_step": result.failed_step,
        "updated_at": now,
    }
    if result.new_status is ProductionStatus.ARCHIVED:
        if result.status_before_archive is None:  # o domínio sempre preenche ao arquivar
            raise DomainError(
                code="production.invalid_transition", title="Transição inválida", status=409
            )
        values["status_before_archive"] = result.status_before_archive.value
        values["archived_at"] = now
    elif row.status == ProductionStatus.ARCHIVED.value:
        values["status_before_archive"] = None
        values["archived_at"] = None
    statement = (
        update(Production)
        .where(Production.id == row.id, Production.updated_at == expected_updated_at)
        .values(**values)
    )
    outcome = await session.execute(statement)
    if cast(CursorResult[Any], outcome).rowcount != 1:
        raise DomainError(
            code="production.conflict",
            title="A produção mudou ao mesmo tempo",
            status=409,
            detail="Recarregue a produção e tente de novo.",
        )
    await session.refresh(row)


def publish_updated(bus: EventBus, project_id: uuid.UUID, production: Production) -> None:
    """Chamar só depois do commit."""
    bus.publish(
        "production.updated",
        {"production_id": str(production.id), "status": production.status},
        project_id=project_id,
    )
