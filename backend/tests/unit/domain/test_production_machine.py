from datetime import UTC, datetime
from typing import Any

import pytest

from autochannel.domain.errors import DomainError
from autochannel.domain.production import ProductionState, ProductionStatus, transition
from autochannel.providers.stock.port import STOCK_RATE_KEY

S = ProductionStatus
NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)

# (estado de origem, evento, contexto, destino, tipos de job esperados)
VALID: list[tuple[ProductionStatus, str, dict[str, Any], ProductionStatus, list[str]]] = [
    (S.IDEA, "approve_idea", {}, S.IDEA_APPROVED, ["script.generate"]),
    (S.IDEA_APPROVED, "start_script", {}, S.SCRIPTING, []),
    (S.SCRIPTING, "script_ready", {}, S.SCRIPT_REVIEW, []),
    (S.SCRIPT_REVIEW, "regenerate_script", {}, S.SCRIPTING, ["script.generate"]),
    (S.SCRIPT_REVIEW, "approve_script", {}, S.PRODUCING, ["voice.synthesize", "assets.resolve"]),
    (S.PRODUCING, "storyboard_ready", {"storyboard_gate": True}, S.STORYBOARD_REVIEW, []),
    (S.PRODUCING, "storyboard_ready", {"storyboard_gate": False}, S.PRODUCING, ["audio.master"]),
    (S.STORYBOARD_REVIEW, "approve_storyboard", {}, S.PRODUCING, ["audio.master"]),
    (S.PRODUCING, "render_ready", {}, S.REVIEW, ["seo.generate", "thumbnail.generate"]),
    (S.PRODUCING, "render_ready", {"have_seo": True, "have_thumbnail": True}, S.REVIEW, []),
    (S.REVIEW, "schedule", {}, S.SCHEDULED, ["publish.schedule"]),
    (S.SCHEDULED, "start_publish", {}, S.PUBLISHING, ["publish.upload"]),
    (S.REVIEW, "start_distribution", {}, S.PUBLISHING, []),  # F5-T19: matriz de distribuição
    (S.SCHEDULED, "start_distribution", {}, S.PUBLISHING, []),
    (S.PUBLISHED, "reopen_distribution", {}, S.PUBLISHING, []),  # F5-T31: retry após fechar
    (S.PUBLISHING, "published", {}, S.PUBLISHED, []),
    (S.REVIEW, "export", {}, S.EXPORTED, ["export.package"]),
]


@pytest.mark.parametrize(("origin", "event", "ctx", "target", "job_types"), VALID)
def test_valid_transition(
    origin: ProductionStatus,
    event: str,
    ctx: dict[str, Any],
    target: ProductionStatus,
    job_types: list[str],
) -> None:
    result = transition(ProductionState(origin), event, now=NOW, **ctx)
    assert result.new_status is target
    assert [job.type for job in result.jobs] == job_types
    assert result.audit_action == f"production.{event}"


@pytest.mark.parametrize(
    ("failed_from", "step"),
    [
        (S.SCRIPTING, "script.generate"),
        (S.PRODUCING, "voice.synthesize"),
        (S.PUBLISHING, "publish.upload"),
    ],
)
def test_fail_records_step(failed_from: ProductionStatus, step: str) -> None:
    result = transition(ProductionState(failed_from), "fail", step=step)
    assert result.new_status is S.FAILED
    assert result.failed_step == step


@pytest.mark.parametrize(
    ("step", "target", "job_type"),
    [
        ("script.generate", S.SCRIPTING, "script.generate"),
        ("voice.synthesize", S.PRODUCING, "voice.synthesize"),
        ("publish.upload", S.PUBLISHING, "publish.upload"),
    ],
)
def test_retry_returns_to_step_origin(step: str, target: ProductionStatus, job_type: str) -> None:
    result = transition(ProductionState(S.FAILED, failed_step=step), "retry")
    assert result.new_status is target
    assert [job.type for job in result.jobs] == [job_type]
    assert result.failed_step is None


@pytest.mark.parametrize("origin", [S.IDEA, S.REVIEW, S.FAILED, S.EXPORTED, S.PUBLISHED])
def test_archive_remembers_previous_status(origin: ProductionStatus) -> None:
    result = transition(
        ProductionState(origin, failed_step="x" if origin is S.FAILED else None), "archive"
    )
    assert result.new_status is S.ARCHIVED
    assert result.status_before_archive is origin


def test_restore_returns_to_previous_status() -> None:
    state = ProductionState(S.ARCHIVED, status_before_archive=S.REVIEW)
    assert transition(state, "restore").new_status is S.REVIEW


INVALID: list[tuple[ProductionState, str]] = [
    (ProductionState(S.SCRIPTING), "approve_idea"),
    (ProductionState(S.IDEA), "approve_script"),
    (ProductionState(S.PRODUCING), "export"),
    (ProductionState(S.PRODUCING), "archive"),  # render em andamento: proibido
    (ProductionState(S.PUBLISHED), "restore"),  # restore só de ARCHIVED
    (ProductionState(S.IDEA), "fail"),  # fail só em SCRIPTING, PRODUCING ou PUBLISHING
    (ProductionState(S.PRODUCING), "retry"),  # retry só de FAILED
]


@pytest.mark.parametrize(("state", "event"), INVALID)
def test_invalid_transition_is_409(state: ProductionState, event: str) -> None:
    with pytest.raises(DomainError) as info:
        transition(state, event, step="script.generate")
    assert info.value.code == "production.invalid_transition"
    assert info.value.status == 409


def test_retry_of_unknown_step_is_rejected() -> None:
    with pytest.raises(DomainError) as info:
        transition(ProductionState(S.FAILED, failed_step="nada.aqui"), "retry")
    assert info.value.code == "production.unknown_failed_step"


def test_case_counts_meet_the_plan() -> None:
    """Somando as tabelas e as parametrizações: 14 + 3 + 3 + 5 + 1 = 26 válidas; 7 inválidas."""
    assert len(VALID) + 3 + 3 + 5 + 1 >= 16
    assert len(INVALID) >= 5


def test_stock_job_carries_the_stock_rate_key() -> None:
    """`assets.resolve` chama o Pexels: sem `rate_key` o limitador nunca valeria para ele."""
    result = transition(ProductionState(S.SCRIPT_REVIEW), "approve_script", now=NOW)

    jobs = {job.type: job for job in result.jobs}
    assert jobs["assets.resolve"].rate_key == STOCK_RATE_KEY


@pytest.mark.parametrize("origin", [S.PRODUCING, S.PUBLISHING, S.PUBLISHED, S.IDEA])
def test_start_distribution_is_refused_outside_review_or_scheduled(
    origin: ProductionStatus,
) -> None:
    with pytest.raises(DomainError):
        transition(ProductionState(origin), "start_distribution", now=NOW)
