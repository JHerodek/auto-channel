"""Serviço transacional da produção: aplica evento, enfileira jobs e audita numa transação.

O chamador faz o commit. A publicação `production.updated` no EventBus deve vir **depois** do
commit (`publish_updated`), para ninguém receber um evento de uma transação que não existe.
"""

import hashlib
import json
import uuid
from collections.abc import Mapping
from datetime import datetime
from typing import Any, cast

import structlog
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
    can_apply,
    transition,
)
from autochannel.jobs.queue import enqueue
from autochannel.jobs.types import Capability
from autochannel.pipeline.approvals import APPROVAL_STAGES, record_approval
from autochannel.providers.registry import llm_rate_key

log = structlog.get_logger()

# Jobs que chamam o LLM: precisam de `rate_key` para o limitador valer na reserva (CLAUDE.md).
LLM_JOB_TYPES = frozenset({"script.generate", "seo.generate", "thumbnail.generate"})


def _input_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _idempotency_key(
    project_id: uuid.UUID,
    production_id: uuid.UUID,
    job_type: str,
    payload: dict[str, Any],
    transition_token: str,
) -> str:
    """`transition_token` distingue transições que repetem o mesmo job (ex.: regenerar o roteiro).

    Sem ele, o segundo `script.generate` (ou `voice.synthesize` após reaprovar) teria a mesma chave
    do job já concluído e nada seria enfileirado.
    """
    return hashlib.sha256(
        f"{project_id}:{production_id}:{job_type}:{_input_hash(payload)}:{transition_token}".encode()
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
    job_payload: dict[str, Any] | None = None,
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
    transition_token = f"{event}:{row.current_script_id}:{expected_updated_at.isoformat()}"

    await _write_status(session, row, result, now, expected_updated_at)
    if event in APPROVAL_STAGES:
        await record_approval(
            session,
            project_id=project_id,
            production_id=production_id,
            stage=APPROVAL_STAGES[event],
            snapshot=await _approval_snapshot(session, row, event, before_status),
            user_id=None,
        )
    for job in result.jobs:
        rate_key = job.rate_key
        if rate_key is None and job.type in LLM_JOB_TYPES:
            rate_key = await llm_rate_key(session, project_id)
        payload = {**job.payload, **(job_payload or {}), "production_id": str(production_id)}
        await enqueue(
            session,
            job.type,
            payload,
            now=now,
            project_id=project_id,
            rate_key=rate_key,
            required_capability=Capability(job.capability),
            idempotency_key=_idempotency_key(
                project_id, production_id, job.type, payload, transition_token
            ),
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


async def _approval_snapshot(
    session: AsyncSession, row: Production, event: str, before_status: str
) -> dict[str, Any]:
    """O que foi aprovado: a versão do roteiro, a ideia ou o render no momento da decisão."""
    snapshot: dict[str, Any] = {"event": event, "status_before": before_status}
    if event == "approve_script" and row.current_script_id is not None:
        script = await session.get(Script, row.current_script_id)
        if script is not None:
            snapshot["script_id"] = str(script.id)
            snapshot["script_version"] = script.version
    if event == "approve_idea" and row.idea_id is not None:
        snapshot["idea_id"] = str(row.idea_id)
    if event in {"schedule", "export"}:
        snapshot["selected_thumbnail_id"] = (
            str(row.selected_thumbnail_id) if row.selected_thumbnail_id else None
        )
    return snapshot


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


async def fail_for_job(
    session: AsyncSession,
    *,
    project_id: uuid.UUID | None,
    job_type: str,
    payload: Mapping[str, Any] | None,
    now: datetime,
) -> Production | None:
    """Aplica `fail` na produção do job que falhou de vez (`failed`/`dead`).

    Chamar só na falha DEFINITIVA, na transação que grava o job. Só a máquina de estados muda
    o status. Não faz nada (devolve `None`) se o job não tem `production_id`/projeto, se a
    produção não existe, ou se ela não está num estado que aceita `fail` (arquivada, já
    FAILED, em revisão...). A transição roda num savepoint: qualquer erro de domínio (ex.:
    conflito de escrita) é registrado e engolido, para nunca desfazer a falha do job.
    """
    raw = (payload or {}).get("production_id")
    if raw is None or project_id is None:
        return None
    try:
        production_id = uuid.UUID(str(raw))
    except ValueError:
        return None
    row = await session.get(Production, production_id)
    if row is None or row.project_id != project_id:
        return None
    if not can_apply("fail", ProductionStatus(row.status)):
        log.info("production_fail_skipped", production_id=str(production_id), status=row.status)
        return None
    try:
        async with session.begin_nested():
            return await apply_event(
                session,
                project_id=project_id,
                production_id=production_id,
                event="fail",
                now=now,
                actor_type="system",
                step=job_type,
            )
    except DomainError:
        log.warning("production_fail_failed", production_id=str(production_id), exc_info=True)
        return None
