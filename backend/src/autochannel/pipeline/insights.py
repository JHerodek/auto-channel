"""Insights de retenção e "aplicar ao prompt" (F4-T03).

- `insights.generate` {publication_id}: com o snapshot D+7 e a curva de retenção, calcula a queda
  por cena (F4-T02b), chama o LLM com o template `retention_analysis` e grava um `strategy_reports`
  (`kind="retention_insights"`). Insight cuja evidência cita número que não está nos dados enviados
  é descartado: o LLM não pode inventar percentuais.
- `apply_insight`: cria uma NOVA versão do override do projeto do template `script_long`, com a
  instrução acrescentada em "Diretrizes aprendidas". Nunca altera versão anterior.
- `revert_insight`: desativa a versão criada pelo insight; a anterior volta a ser a ativa.
"""

import hashlib
import re
import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.audit.service import LOCAL_ACTOR_ID, record
from autochannel.db.base import utcnow
from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.prompt_template import PromptTemplate
from autochannel.db.models.publication import Publication
from autochannel.db.models.script import Script
from autochannel.db.models.strategy_report import StrategyReport
from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.registry import JobContext, job_handler, today_in
from autochannel.pipeline.llm_calls import call_llm
from autochannel.pipeline.retention import Marker, SceneDrop, drop_per_scene, scene_markers
from autochannel.providers.llm.prompts.render import render
from autochannel.providers.llm.prompts.resolver import get_active_template
from autochannel.providers.llm.prompts.schemas import InsightBatch, InsightOut
from autochannel.providers.llm.usage import record_llm_usage
from autochannel.providers.registry import ProviderRegistry, provider_rate_key
from autochannel.secrets.kek import kek_from_env
from autochannel.secrets.service import CredentialService
from autochannel.settings.service import SettingsService

JOB_TYPE = "insights.generate"
PROMPT_KIND = "retention_analysis"
REPORT_KIND = "retention_insights"
REPORT_PERIOD = "d7"
TARGET_KIND = "script_long"  # o roteiro longo é onde a diretriz entra
TARGET_NAME = "default"
DIRECTIVES_HEADER = "Diretrizes aprendidas:"
APPLY_ACTION = "insight.apply"
REVERT_ACTION = "insight.revert"

# Milhar com ponto (`1.240`, `12.345,6`) vem antes do decimal simples; o ponto de milhar pt-BR
# exige grupos de exatamente 3 dígitos.
_NUMBER = re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?")
# Índices de cena ("Cena 3", "cenas 2 e 3") são rótulos, não métricas: ficam fora da checagem.
_SCENE_REF = re.compile(r"\bcenas?\s+\d+(?:\s*(?:,|e|a|-)\s*\d+)*", re.IGNORECASE)
_TOLERANCE_DECIMALS = 2


def _parse_number(raw: str) -> float:
    if "." in raw and re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", raw):
        return float(raw.replace(".", "").replace(",", "."))
    return float(raw.replace(",", "."))


def numbers_in(text: str) -> list[float]:
    """Números de um texto, em pt-BR: vírgula decimal (`0,82` vira 0.82) e ponto de milhar
    (`1.240` vira 1240). Índices de cena ("Cena 3") não contam."""
    return [_parse_number(match) for match in _NUMBER.findall(_SCENE_REF.sub(" ", text))]


def _same(left: float, right: float) -> bool:
    return round(left, _TOLERANCE_DECIMALS) == round(right, _TOLERANCE_DECIMALS)


def allowed_numbers(
    drops_text: str, drops: Sequence[SceneDrop], views: int, duration_s: float
) -> list[float]:
    """Números que o insight pode citar: os que aparecem nos dados enviados, mais as formas
    arredondadas (fração e percentual) de cada valor de queda."""
    allowed = [*numbers_in(drops_text), float(views), float(duration_s)]
    for drop in drops:
        for value in (drop.start_ratio, drop.retention_at_start, drop.retention_at_end, drop.drop):
            allowed.extend([round(value, _TOLERANCE_DECIMALS), round(value * 100), value * 100])
    return allowed


def insight_is_grounded(insight: InsightOut, allowed: Sequence[float]) -> bool:
    """Todo número do achado e da evidência tem de estar na lista permitida."""
    text = " ".join([insight.finding, *insight.evidence])
    return all(any(_same(number, value) for value in allowed) for number in numbers_in(text))


def filter_insights(
    insights: Sequence[InsightOut], allowed: Sequence[float]
) -> tuple[list[InsightOut], int]:
    """Separa os insights com evidência fundamentada dos que citam número inventado."""
    kept = [insight for insight in insights if insight_is_grounded(insight, allowed)]
    return kept, len(insights) - len(kept)


def _format_number(value: float) -> str:
    return f"{value:.2f}".replace(".", ",")


def format_drops(drops: Sequence[SceneDrop], index_of: dict[str, int]) -> str:
    """Uma linha por cena, no texto que entra no prompt."""
    lines = [
        (
            f"- Cena {index_of[drop.scene_id]}: início aos "
            f"{round(drop.start_ratio * 100)}% do vídeo, "
            f"retenção {_format_number(drop.retention_at_start)} → "
            f"{_format_number(drop.retention_at_end)}, queda de "
            f"{round(drop.drop * 100)} pontos percentuais"
        )
        for drop in drops
    ]
    return "\n".join(lines)


def _neutralize_jinja(text: str) -> str:
    """O texto vem de IA e entra no código do template: sem delimitadores Jinja e em uma linha."""
    flat = " ".join(text.split())
    return flat.replace("{{", "{ {").replace("{%", "{ %").replace("{#", "{ #")


def append_directive(system_prompt: str, instruction: str) -> str:
    """Acrescenta a instrução ao bloco "Diretrizes aprendidas" (cria o bloco se não existir)."""
    line = f"- {_neutralize_jinja(instruction.strip())}"
    if DIRECTIVES_HEADER in system_prompt:
        return f"{system_prompt.rstrip()}\n{line}"
    return f"{system_prompt.rstrip()}\n\n{DIRECTIVES_HEADER}\n{line}"


def _insight_id(report_id: uuid.UUID, index: int, insight: InsightOut) -> str:
    """Id estável do insight dentro do relatório (não depende de sorteio)."""
    seed = f"{report_id}:{index}:{insight.prompt_instruction}"
    return str(uuid.UUID(hashlib.sha256(seed.encode()).hexdigest()[:32]))


def _insight_state(insight_id: str, insight: InsightOut) -> dict[str, Any]:
    return {
        "id": insight_id,
        "finding": insight.finding,
        "evidence": list(insight.evidence),
        "recommendation": insight.recommendation,
        "prompt_instruction": insight.prompt_instruction,
        "applied": False,
    }


@job_handler(JOB_TYPE)
async def generate_insights(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    publication_id = uuid.UUID(str(payload["publication_id"]))

    # 1) leitura: snapshot D+7 com curva, áudio mestre (fronteiras das cenas) e template
    async with ctx.session_factory() as session:
        publication = await session.scalar(
            select(Publication).where(
                Publication.id == publication_id, Publication.project_id == ctx.project_id
            )
        )
        if publication is None:
            raise PermanentError("publication.not_found", "publicação não existe")
        snapshot = await session.scalar(
            select(AnalyticsSnapshot).where(
                AnalyticsSnapshot.publication_id == publication_id,
                AnalyticsSnapshot.window == REPORT_PERIOD,
            )
        )
        if snapshot is None or not snapshot.retention_curve:
            return {"status": "skipped", "reason": "sem snapshot d7 com curva"}
        production = await session.get(Production, publication.production_id)
        if production is None:
            raise PermanentError("production.not_found", "produção não existe")
        master = (
            await session.scalars(
                select(AudioMaster)
                .where(AudioMaster.production_id == production.id)
                .order_by(AudioMaster.created_at.desc())
            )
        ).first()
        if master is None:
            return {"status": "skipped", "reason": "sem áudio mestre"}
        project = await session.get(Project, publication.project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        script = (
            await session.get(Script, production.current_script_id)
            if production.current_script_id
            else None
        )
        curve = [float(value) for value in (snapshot.retention_curve or [])]
        markers: list[Marker] = scene_markers(master.scene_boundaries, master.duration_s)
        drops = drop_per_scene(curve, markers)
        if not drops:
            return {"status": "skipped", "reason": "curva sem cenas"}
        index_of = {marker.scene_id: position + 1 for position, marker in enumerate(markers)}
        drops_text = format_drops(drops, index_of)
        template = await get_active_template(session, PROMPT_KIND, project.id)
        resolved = await SettingsService(session).resolve_for("ai", project.id)
        kek = ctx.kek or kek_from_env("")
        provider = await ProviderRegistry(
            CredentialService(session, kek), SettingsService(session), allow_fake=ctx.allow_fake
        ).llm(project.id)
        variables: dict[str, Any] = {
            "language": project.language,
            "project_name": project.name,
            "niche": project.niche or "",
            "audience": project.audience or "",
            "tone_of_voice": project.tone_of_voice or "",
            "duration_s": round(master.duration_s, 1),
            "views": snapshot.views,
            "hook_text": str(script.content.get("hook", "")) if script is not None else "",
            "drops": drops_text,
        }
        system = render(template.system_prompt, variables)
        user = render(template.user_template, variables)
        allowed = allowed_numbers(drops_text, drops, snapshot.views, master.duration_s)
        temperature = float(resolved.values["temperature"])
        rate_key = provider_rate_key(resolved.values)
        timezone, project_id = project.timezone, project.id

    # 2) chamada ao provedor (fora de transação)
    result = await call_llm(
        ctx,
        rate_key,
        provider.generate_structured(
            system=system, user=user, schema=InsightBatch, temperature=temperature
        ),
    )

    # 3) validação pelos números enviados e gravação do relatório
    kept, discarded = filter_insights(result.parsed.insights, allowed)
    report_id = uuid.uuid4()
    now = utcnow()
    insights = [
        _insight_state(_insight_id(report_id, position, insight), insight)
        for position, insight in enumerate(kept)
    ]
    async with ctx.session_factory() as session:
        await record_llm_usage(
            session, project_id, provider.name, result, ctx.job_id, today_in(timezone)
        )
        session.add(
            StrategyReport(
                id=report_id,
                project_id=project_id,
                kind=REPORT_KIND,
                period=REPORT_PERIOD,
                content={
                    "publication_id": str(publication_id),
                    "insights": insights,
                    "discarded": discarded,
                },
                model=result.model,
                applied=False,
                created_at=now,
                updated_at=now,
            )
        )
        await session.commit()
    return {"status": "ok", "report_id": str(report_id), "kept": len(kept), "discarded": discarded}


# --- aplicar e desfazer (chamados pela API, na sessão da requisição) ---


async def _reports(session: AsyncSession, project_id: uuid.UUID) -> list[StrategyReport]:
    rows = await session.scalars(
        select(StrategyReport)
        .where(StrategyReport.project_id == project_id, StrategyReport.kind == REPORT_KIND)
        .order_by(StrategyReport.created_at.desc())
    )
    return list(rows.all())


async def list_insights(session: AsyncSession, project_id: uuid.UUID) -> list[dict[str, Any]]:
    """Todos os insights do projeto, do relatório mais recente para o mais antigo."""
    items: list[dict[str, Any]] = []
    for report in await _reports(session, project_id):
        for item in report.content.get("insights", []):
            items.append({**item, "report_id": str(report.id), "created_at": report.created_at})
    return items


async def find_insight(
    session: AsyncSession, project_id: uuid.UUID, insight_id: uuid.UUID
) -> tuple[StrategyReport, int]:
    for report in await _reports(session, project_id):
        for index, item in enumerate(report.content.get("insights", [])):
            if item.get("id") == str(insight_id):
                return report, index
    raise DomainError(code="insight.not_found", title="Insight não encontrado", status=404)


def _set_item(report: StrategyReport, index: int, item: dict[str, Any]) -> None:
    """Reatribui o JSON inteiro: mutar por dentro não marca a coluna como alterada."""
    insights = [dict(entry) for entry in report.content.get("insights", [])]
    insights[index] = item
    report.content = {**report.content, "insights": insights}
    report.applied = any(entry.get("applied") for entry in insights)


async def _next_project_version(session: AsyncSession, project_id: uuid.UUID, name: str) -> int:
    current = await session.scalar(
        select(PromptTemplate.version)
        .where(
            PromptTemplate.scope_type == "project",
            PromptTemplate.scope_id == project_id,
            PromptTemplate.kind == TARGET_KIND,
            PromptTemplate.name == name,
        )
        .order_by(PromptTemplate.version.desc())
        .limit(1)
    )
    return (current or 0) + 1


async def apply_insight(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    report_id: uuid.UUID,
    insight_index: int,
    now: datetime,
    ip: str | None = None,
) -> PromptTemplate:
    """Cria a nova versão do override do projeto com a diretriz. Não toca nas versões anteriores."""
    report = await session.get(StrategyReport, report_id)
    if report is None or report.project_id != project_id or report.kind != REPORT_KIND:
        raise DomainError(code="insight.not_found", title="Insight não encontrado", status=404)
    items = report.content.get("insights", [])
    if not 0 <= insight_index < len(items):
        raise DomainError(code="insight.not_found", title="Insight não encontrado", status=404)
    item = dict(items[insight_index])
    if item.get("applied"):
        raise DomainError(code="insight.already_applied", title="Diretriz já aplicada", status=409)
    active = await get_active_template(session, TARGET_KIND, project_id)
    version = await _next_project_version(session, project_id, active.name)
    template = PromptTemplate(
        scope_type="project",
        scope_id=project_id,
        kind=TARGET_KIND,
        name=active.name,
        version=version,
        system_prompt=append_directive(active.system_prompt, str(item["prompt_instruction"])),
        user_template=active.user_template,
        output_schema=active.output_schema,
        variables=active.variables,
        is_active=True,
    )
    session.add(template)
    await session.flush()
    item["applied"] = True
    item["applied_template_id"] = str(template.id)
    _set_item(report, insight_index, item)
    report.updated_at = now
    await record(
        session,
        actor_type="user",
        actor_id=LOCAL_ACTOR_ID,
        project_id=project_id,
        action=APPLY_ACTION,
        entity="strategy_report",
        entity_id=str(report.id),
        now=now,
        after={
            "insight_index": insight_index,
            "template_id": str(template.id),
            "template_version": version,
        },
        ip=ip,
    )
    return template


async def revert_insight(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    report_id: uuid.UUID,
    insight_index: int,
    now: datetime,
    ip: str | None = None,
) -> None:
    """Desativa a versão criada pelo insight. Só a mais recente pode ser desfeita: as anteriores
    continuam ativas e a última versão ativa passa a ser a anterior."""
    report = await session.get(StrategyReport, report_id)
    if report is None or report.project_id != project_id or report.kind != REPORT_KIND:
        raise DomainError(code="insight.not_found", title="Insight não encontrado", status=404)
    items = report.content.get("insights", [])
    if not 0 <= insight_index < len(items):
        raise DomainError(code="insight.not_found", title="Insight não encontrado", status=404)
    item = dict(items[insight_index])
    if not item.get("applied"):
        raise DomainError(code="insight.not_applied", title="Diretriz não aplicada", status=409)
    template = await session.get(PromptTemplate, uuid.UUID(str(item["applied_template_id"])))
    if template is None:
        raise DomainError(code="insight.not_found", title="Versão do prompt sumiu", status=409)
    latest = await session.scalar(
        select(PromptTemplate)
        .where(
            PromptTemplate.scope_type == "project",
            PromptTemplate.scope_id == project_id,
            PromptTemplate.kind == TARGET_KIND,
            PromptTemplate.name == template.name,
            PromptTemplate.is_active.is_(True),
        )
        .order_by(PromptTemplate.version.desc())
        .limit(1)
    )
    if latest is None or latest.id != template.id:
        raise DomainError(
            code="insight.revert_not_latest",
            title="Só a versão mais recente pode ser desfeita",
            status=409,
            detail="Desfaça primeiro as diretrizes aplicadas depois desta.",
        )
    template.is_active = False
    item["applied"] = False
    item.pop("applied_template_id", None)
    _set_item(report, insight_index, item)
    report.updated_at = now
    await record(
        session,
        actor_type="user",
        actor_id=LOCAL_ACTOR_ID,
        project_id=project_id,
        action=REVERT_ACTION,
        entity="strategy_report",
        entity_id=str(report.id),
        now=now,
        after={"insight_index": insight_index, "template_id": str(template.id)},
        ip=ip,
    )
