"""Máquina de estados da produção (ARQUITETURA §4.2). Função pura: sem I/O e sem ORM.

`transition` devolve o novo estado e os jobs a enfileirar; quem grava é o serviço
transacional (F1-T04, passo 4), que cria os jobs na mesma transação do status.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from autochannel.domain.errors import DomainError


class ProductionStatus(StrEnum):
    IDEA = "IDEA"
    IDEA_APPROVED = "IDEA_APPROVED"
    SCRIPTING = "SCRIPTING"
    SCRIPT_REVIEW = "SCRIPT_REVIEW"
    PRODUCING = "PRODUCING"
    STORYBOARD_REVIEW = "STORYBOARD_REVIEW"
    REVIEW = "REVIEW"
    SCHEDULED = "SCHEDULED"
    PUBLISHING = "PUBLISHING"
    PUBLISHED = "PUBLISHED"
    EXPORTED = "EXPORTED"
    FAILED = "FAILED"
    ARCHIVED = "ARCHIVED"


@dataclass(frozen=True)
class JobSpec:
    type: str
    payload: dict[str, Any] = field(default_factory=dict)
    rate_key: str | None = None
    capability: str = "io"


@dataclass(frozen=True)
class ProductionState:
    status: ProductionStatus
    failed_step: str | None = None
    status_before_archive: ProductionStatus | None = None


@dataclass(frozen=True)
class TransitionResult:
    new_status: ProductionStatus
    jobs: list[JobSpec]
    failed_step: str | None
    audit_action: str
    status_before_archive: ProductionStatus | None = None


S = ProductionStatus

# Eventos com origem e destino fixos: evento -> (origens, destino, jobs).
_FIXED: dict[str, tuple[frozenset[ProductionStatus], ProductionStatus, tuple[JobSpec, ...]]] = {
    "approve_idea": (frozenset({S.IDEA}), S.IDEA_APPROVED, (JobSpec("script.generate"),)),
    "start_script": (frozenset({S.IDEA_APPROVED}), S.SCRIPTING, ()),
    "script_ready": (frozenset({S.SCRIPTING}), S.SCRIPT_REVIEW, ()),
    "regenerate_script": (
        frozenset({S.SCRIPT_REVIEW}),
        S.SCRIPTING,
        (JobSpec("script.generate"),),
    ),
    "approve_script": (
        frozenset({S.SCRIPT_REVIEW}),
        S.PRODUCING,
        (
            JobSpec("voice.synthesize"),
            # Busca de mídia: precisa de rate_key (igual a STOCK_RATE_KEY em providers/stock).
            # Cada banco passa ainda pelo limitador da própria cota (stock/throttle.py).
            JobSpec("assets.resolve", rate_key="stock:default"),
        ),
    ),
    "approve_storyboard": (
        frozenset({S.STORYBOARD_REVIEW}),
        S.PRODUCING,
        (JobSpec("audio.master"),),
    ),
    "schedule": (frozenset({S.REVIEW}), S.SCHEDULED, (JobSpec("publish.schedule"),)),
    "start_publish": (frozenset({S.SCHEDULED}), S.PUBLISHING, (JobSpec("publish.upload"),)),
    # F5-T19: a matriz de distribuição enfileira os envios por conta própria; o evento só move o
    # estado (sem jobs), e vários agendamentos seguidos não repetem a transição.
    "start_distribution": (frozenset({S.REVIEW, S.SCHEDULED}), S.PUBLISHING, ()),
    # F5-T31: tentar de novo uma publicação depois de a produção fechar a reabre, e o fim do envio
    # a fecha de novo.
    "reopen_distribution": (frozenset({S.PUBLISHED}), S.PUBLISHING, ()),
    "published": (frozenset({S.PUBLISHING}), S.PUBLISHED, ()),
    "export": (frozenset({S.REVIEW}), S.EXPORTED, (JobSpec("export.package"),)),
}

# Estados de onde se pode arquivar (nunca PRODUCING: render em andamento).
_ARCHIVABLE = frozenset(
    {S.IDEA, S.IDEA_APPROVED, S.SCRIPT_REVIEW, S.REVIEW, S.FAILED, S.EXPORTED, S.PUBLISHED}
)
_FAILABLE = frozenset({S.SCRIPTING, S.PRODUCING, S.PUBLISHING})

# Passo que falhou -> estado para onde o retry volta.
_RETRY_TARGET: tuple[tuple[str, ProductionStatus], ...] = (
    ("script.", S.SCRIPTING),
    ("voice.", S.PRODUCING),
    ("assets.", S.PRODUCING),
    ("audio.", S.PRODUCING),
    ("timeline.", S.PRODUCING),
    ("render.", S.PRODUCING),
    ("publish.", S.PUBLISHING),
)


def _invalid(event: str, status: ProductionStatus, target: str = "?") -> DomainError:
    return DomainError(
        code="production.invalid_transition",
        title="Transição não permitida",
        status=409,
        detail=f"Evento '{event}': de {status} para {target} não permitido.",
    )


def _retry_target(failed_step: str | None) -> ProductionStatus:
    for prefix, target in _RETRY_TARGET:
        if failed_step and failed_step.startswith(prefix):
            return target
    raise DomainError(
        code="production.unknown_failed_step",
        title="Passo com falha desconhecido",
        status=409,
        detail=f"Não há estado de retorno para o passo '{failed_step}'.",
    )


def transition(
    state: ProductionState, event: str, *, now: datetime | None = None, **ctx: Any
) -> TransitionResult:
    """Aplica `event` a `state`. Levanta `DomainError` se a transição não é permitida.

    `now` fica na assinatura para eventos futuros que dependam do relógio; hoje não é usado.
    Contexto aceito: `step` (fail), `storyboard_gate` (storyboard_ready), `have_seo` e
    `have_thumbnail` (render_ready, evita jobs já existentes).
    """
    status = state.status
    audit = f"production.{event}"

    if event in _FIXED:
        sources, target, jobs = _FIXED[event]
        if status not in sources:
            raise _invalid(event, status, target)
        return TransitionResult(target, list(jobs), state.failed_step, audit)

    if event == "storyboard_ready":
        if status is not S.PRODUCING:
            raise _invalid(event, status, S.STORYBOARD_REVIEW)
        if ctx.get("storyboard_gate"):
            return TransitionResult(S.STORYBOARD_REVIEW, [], state.failed_step, audit)
        # Sem portão de storyboard, o áudio mestre segue direto (ficha F1-T04).
        return TransitionResult(S.PRODUCING, [JobSpec("audio.master")], state.failed_step, audit)

    if event == "render_ready":
        if status is not S.PRODUCING:
            raise _invalid(event, status, S.REVIEW)
        render_jobs: list[JobSpec] = []
        if not ctx.get("have_seo"):
            render_jobs.append(JobSpec("seo.generate"))
        if not ctx.get("have_thumbnail"):
            render_jobs.append(JobSpec("thumbnail.generate"))
        return TransitionResult(S.REVIEW, render_jobs, state.failed_step, audit)

    if event == "fail":
        if status not in _FAILABLE:
            raise _invalid(event, status, S.FAILED)
        return TransitionResult(S.FAILED, [], str(ctx.get("step") or ""), audit)

    if event == "retry":
        if status is not S.FAILED:
            raise _invalid(event, status, "estado de origem do passo")
        target = _retry_target(state.failed_step)
        retry_job = JobSpec(state.failed_step or "")
        return TransitionResult(target, [retry_job], None, audit)

    if event == "archive":
        if status not in _ARCHIVABLE:
            raise _invalid(event, status, S.ARCHIVED)
        return TransitionResult(
            S.ARCHIVED, [], state.failed_step, audit, status_before_archive=status
        )

    if event == "restore":
        if status is not S.ARCHIVED or state.status_before_archive is None:
            raise _invalid(event, status, "estado anterior ao arquivamento")
        return TransitionResult(state.status_before_archive, [], state.failed_step, audit)

    raise DomainError(
        code="production.unknown_event",
        title="Evento desconhecido",
        status=400,
        detail=f"'{event}' não é um evento da máquina de estados.",
    )


def can_apply(event: str, status: ProductionStatus) -> bool:
    """Se `event` é aceito a partir de `status`. Mesma regra de `transition`, sem efeitos."""
    if event in _FIXED:
        return status in _FIXED[event][0]
    if event == "fail":
        return status in _FAILABLE
    if event == "archive":
        return status in _ARCHIVABLE
    if event == "restore":
        return status is S.ARCHIVED
    if event == "retry":
        return status is S.FAILED
    return False


def fixed_transitions() -> list[dict[str, object]]:
    """Transições de origem e destino fixos, para a UI do Kanban validar arrastes (F3-T05)."""
    return [
        {
            "event": event,
            "from": sorted(status.value for status in origins),
            "to": target.value,
        }
        for event, (origins, target, _jobs) in sorted(_FIXED.items())
    ]
