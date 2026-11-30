"""Insights de retenção e "aplicar ao prompt" (F4-T03).

`insights.generate` lê a curva mais recente do projeto, calcula as quedas por cena, pede ao LLM
até 5 achados e descarta os que citam número que não está nos dados enviados. Os aprovados viram
um `StrategyReport` (`kind="retention_insights"`).

`apply_insight` cria uma **nova versão** do template de roteiro do projeto com a diretriz; a versão
anterior nunca muda. `revert_insight` volta a ativar a versão anterior.
"""

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.audit.service import record
from autochannel.db.base import utcnow
from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.project import Project
from autochannel.db.models.prompt_template import PromptTemplate
from autochannel.db.models.publication import Publication
from autochannel.db.models.strategy_report import StrategyReport
from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.pipeline.analytics_read import retention_drops
from autochannel.pipeline.llm_calls import call_llm
from autochannel.pipeline.retention import SceneDrop
from autochannel.providers.llm.prompts.render import render
from autochannel.providers.llm.prompts.resolver import get_active_template
from autochannel.providers.llm.prompts.schemas import InsightBatch, InsightOut
from autochannel.providers.registry import ProviderRegistry, provider_rate_key
from autochannel.secrets.kek import kek_from_env
from autochannel.secrets.service import CredentialService
from autochannel.settings.service import SettingsService

KIND = "retention_analysis"
REPORT_KIND = "retention_insights"
APPLY_KIND = "script_long"
GUIDELINES_HEADER = "Diretrizes aprendidas:"
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
TOLERANCE = 0.005


def numbers_in(text: str) -> list[float]:
    return [float(match.replace(",", ".")) for match in NUMBER.findall(text)]


def allowed_numbers(drops: list[SceneDrop], extra: list[float]) -> list[float]:
    """Números que o LLM pode citar: frações, percentuais, índices das cenas e `extra`."""
    allowed: list[float] = list(extra)
    for drop in drops:
        for value in (drop.retention_at_start, drop.retention_at_end, drop.drop):
            allowed.append(round(value, 2))
            allowed.append(round(value * 100))
        allowed.append(float(drop.index))
    return allowed


def is_grounded(insight: InsightOut, allowed: list[float]) -> bool:
    """Todo número da evidência tem de existir nos dados enviados (nada inventado)."""
    for number in (n for text in insight.evidence for n in numbers_in(text)):
        if not any(abs(number - value) <= TOLERANCE for value in allowed):
            return False
    return True


def _report_out_of_project(report: StrategyReport | None, project_id: uuid.UUID) -> StrategyReport:
    if report is None or report.project_id != project_id or report.kind != REPORT_KIND:
        raise DomainError(code="insight.not_found", title="Relatório não encontrado", status=404)
    return report


@job_handler("insights.generate")
async def generate_insights(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    project_id = uuid.UUID(str(payload["project_id"]))
    async with ctx.session_factory() as session:
        project = await session.get(Project, project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        latest = await session.execute(
            select(AnalyticsSnapshot, Publication)
            .join(Publication, Publication.id == AnalyticsSnapshot.publication_id)
            .where(
                AnalyticsSnapshot.project_id == project_id,
                AnalyticsSnapshot.window == "d7",
                AnalyticsSnapshot.retention_curve.is_not(None),
            )
            .order_by(AnalyticsSnapshot.captured_at.desc())
            .limit(1)
        )
        found = latest.first()
        if found is None:
            return {"generated": 0, "reason": "sem curva d7 ainda"}
        snapshot, publication = found
        curve = [float(v) for v in snapshot.retention_curve or []]
        duration_s, drops, narration = await retention_drops(
            session, publication.production_id, curve
        )
        if not drops:
            return {"generated": 0, "reason": "sem cenas medidas"}
        template = await get_active_template(session, KIND, project_id)
        resolved = await SettingsService(session).resolve_for("ai", project_id)
        kek = ctx.kek or kek_from_env("")
        provider = await ProviderRegistry(
            CredentialService(session, kek), SettingsService(session), allow_fake=ctx.allow_fake
        ).llm(project_id)
        hook_scene = narration.get(drops[0].scene_id, "")
        variables: dict[str, Any] = {
            "project_name": project.name,
            "niche": project.niche or "",
            "language": project.language,
            "views": snapshot.views,
            "duration_s": round(duration_s, 1),
            "hook_text": hook_scene,
            "drops_json": "\n".join(
                f"- cena {d.index}: início {d.retention_at_start:.2f}, "
                f"fim {d.retention_at_end:.2f}, queda {d.drop:.2f}"
                for d in drops
            ),
        }
        system = render(template.system_prompt, variables)
        user = render(template.user_template, variables)
        temperature = float(resolved.values["temperature"])
        rate_key = provider_rate_key(resolved.values)
        model = str(resolved.values["model"])
        allowed = allowed_numbers(drops, [float(snapshot.views), float(len(drops))])
        period = "d7"

    result = await call_llm(
        ctx,
        rate_key,
        provider.generate_structured(
            system=system, user=user, schema=InsightBatch, temperature=temperature
        ),
    )
    kept = [i for i in result.parsed.insights if is_grounded(i, allowed)]
    discarded = len(result.parsed.insights) - len(kept)

    async with ctx.session_factory() as session:
        session.add(
            StrategyReport(
                project_id=project_id,
                kind=REPORT_KIND,
                period=period,
                content={
                    "insights": [i.model_dump() for i in kept],
                    "discarded": discarded,
                    "snapshot_id": str(snapshot.id),
                    "generated_at": utcnow().isoformat(),
                },
                model=model,
                applied=False,
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        await session.commit()
    return {"generated": len(kept), "discarded": discarded}


async def _latest_project_version(
    session: AsyncSession, project_id: uuid.UUID, name: str
) -> PromptTemplate | None:
    return await session.scalar(
        select(PromptTemplate)
        .where(
            PromptTemplate.scope_type == "project",
            PromptTemplate.scope_id == project_id,
            PromptTemplate.kind == APPLY_KIND,
            PromptTemplate.name == name,
        )
        .order_by(PromptTemplate.version.desc())
        .limit(1)
    )


async def apply_insight(
    session: AsyncSession, project_id: uuid.UUID, report_id: uuid.UUID, index: int
) -> int:
    """Cria a versão nova do roteiro com a diretriz. Devolve o número da versão criada."""
    report = _report_out_of_project(await session.get(StrategyReport, report_id), project_id)
    insights = report.content.get("insights", [])
    if not 0 <= index < len(insights):
        raise DomainError(code="insight.not_found", title="Achado não encontrado", status=404)
    if report.applied:
        raise DomainError(code="insight.already_applied", title="Já aplicado", status=409)
    instruction = str(insights[index]["prompt_instruction"])
    base = await get_active_template(session, APPLY_KIND, project_id)
    latest = await _latest_project_version(session, project_id, base.name)
    next_version = (latest.version + 1) if latest is not None else 1

    active_rows = (
        await session.scalars(
            select(PromptTemplate).where(
                PromptTemplate.scope_type == "project",
                PromptTemplate.scope_id == project_id,
                PromptTemplate.kind == APPLY_KIND,
                PromptTemplate.name == base.name,
                PromptTemplate.is_active.is_(True),
            )
        )
    ).all()
    for row in active_rows:
        row.is_active = False

    base_prompt = base.system_prompt.split(f"\n\n{GUIDELINES_HEADER}")[0]
    session.add(
        PromptTemplate(
            scope_type="project",
            scope_id=project_id,
            kind=APPLY_KIND,
            name=base.name,
            version=next_version,
            system_prompt=f"{base_prompt}\n\n{GUIDELINES_HEADER}\n- {instruction}",
            user_template=base.user_template,
            output_schema=base.output_schema,
            variables=base.variables,
            is_active=True,
            created_at=utcnow(),
            updated_at=utcnow(),
        )
    )
    report.applied = True
    report.content = {
        **report.content,
        "applied": {"index": index, "template_version": next_version, "name": base.name},
    }
    report.updated_at = utcnow()
    await record(
        session,
        actor_type="user",
        actor_id=None,
        project_id=project_id,
        action="insight.apply",
        entity="strategy_report",
        entity_id=str(report.id),
        now=datetime.now(UTC),
        after={"template_version": next_version},
    )
    await session.flush()
    return next_version


async def revert_insight(
    session: AsyncSession, project_id: uuid.UUID, report_id: uuid.UUID
) -> None:
    """Desativa a versão criada pelo achado e reativa a anterior (ou o global, se não houver)."""
    report = _report_out_of_project(await session.get(StrategyReport, report_id), project_id)
    applied = report.content.get("applied")
    if not report.applied or not applied:
        raise DomainError(code="insight.not_applied", title="Nada a desfazer", status=409)
    created = await session.scalar(
        select(PromptTemplate).where(
            PromptTemplate.scope_type == "project",
            PromptTemplate.scope_id == project_id,
            PromptTemplate.kind == APPLY_KIND,
            PromptTemplate.name == applied["name"],
            PromptTemplate.version == applied["template_version"],
        )
    )
    if created is not None:
        created.is_active = False
    previous = await session.scalar(
        select(PromptTemplate)
        .where(
            PromptTemplate.scope_type == "project",
            PromptTemplate.scope_id == project_id,
            PromptTemplate.kind == APPLY_KIND,
            PromptTemplate.name == applied["name"],
            PromptTemplate.version < applied["template_version"],
        )
        .order_by(PromptTemplate.version.desc())
        .limit(1)
    )
    if previous is not None:
        previous.is_active = True
    report.applied = False
    content = dict(report.content)
    content.pop("applied", None)
    report.content = content
    report.updated_at = utcnow()
    await record(
        session,
        actor_type="user",
        actor_id=None,
        project_id=project_id,
        action="insight.revert",
        entity="strategy_report",
        entity_id=str(report.id),
        now=datetime.now(UTC),
    )
    await session.flush()
