"""Job `ideation.generate`: gera ideias com o provedor de IA e grava só as que não repetem títulos.

Três fases, para não manter transação aberta durante a chamada externa:
1) leitura (sessão curta): projeto, template, títulos existentes e provedor;
2) chamada ao provedor (fora de qualquer transação);
3) escrita: ideias novas, uso de tokens e evento `idea.updated` depois do commit.
"""

import re
import unicodedata
import uuid
from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal
from difflib import SequenceMatcher
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.idea import Idea
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.jobs.ratelimit import RateLimiter
from autochannel.jobs.registry import JobContext, job_handler, today_in
from autochannel.providers.llm.errors import (
    InvalidModelOutputError,
    ProviderAuthError,
    ProviderUnavailableError,
    RateLimitedError,
)
from autochannel.providers.llm.prompts.render import render
from autochannel.providers.llm.prompts.resolver import get_active_template
from autochannel.providers.llm.prompts.schemas import IdeaBatch, IdeaOut
from autochannel.providers.llm.usage import record_llm_usage
from autochannel.providers.registry import ProviderRegistry, provider_rate_key
from autochannel.secrets.kek import kek_from_env
from autochannel.secrets.service import CredentialService
from autochannel.settings.service import SettingsService

SIMILARITY_LIMIT = 0.85
MAX_COUNT = 20
RATE_LIMIT_FALLBACK_S = 60.0


def normalize_title(title: str) -> str:
    """Minúsculas, sem acento nem pontuação: `"Sono — 5 Hábitos!"` → `"sono 5 habitos"`."""
    decomposed = unicodedata.normalize("NFKD", title.lower())
    ascii_only = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", ascii_only).split())


def is_duplicate(candidate: str, known: Iterable[str]) -> bool:
    normalized = normalize_title(candidate)
    for other in known:
        reference = normalize_title(other)
        if normalized == reference:
            return True
        if SequenceMatcher(None, normalized, reference).ratio() > SIMILARITY_LIMIT:
            return True
    return False


def select_new_ideas(ideas: list[IdeaOut], existing: list[str]) -> tuple[list[IdeaOut], int]:
    """Devolve (ideias aceitas, descartadas). Títulos aceitos também contam como existentes."""
    accepted: list[IdeaOut] = []
    known = list(existing)
    discarded = 0
    for idea in ideas:
        if is_duplicate(idea.title, known):
            discarded += 1
            continue
        accepted.append(idea)
        known.append(idea.title)
    return accepted, discarded


async def existing_titles(session: AsyncSession, project_id: uuid.UUID) -> list[str]:
    ideas = await session.execute(select(Idea.title).where(Idea.project_id == project_id))
    productions = await session.execute(
        select(Production.working_title).where(Production.project_id == project_id)
    )
    return [*ideas.scalars().all(), *productions.scalars().all()]


def _registry(session: AsyncSession, ctx: JobContext) -> ProviderRegistry:
    kek = ctx.kek or kek_from_env("")  # sem chave mestra, o cofre responde erro claro
    return ProviderRegistry(
        CredentialService(session, kek), SettingsService(session), allow_fake=ctx.allow_fake
    )


async def _mark_rate_limited(ctx: JobContext, rate_key: str, retry_after: float | None) -> None:
    async with ctx.session_factory() as session:
        await RateLimiter().on_rate_limited(
            session, rate_key, retry_after or RATE_LIMIT_FALLBACK_S, now=utcnow()
        )
        await session.commit()


@job_handler("ideation.generate")
async def generate_ideas(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    project_id = uuid.UUID(str(payload["project_id"]))
    count = int(payload.get("count", 5))
    if not 1 <= count <= MAX_COUNT:
        raise PermanentError("ideation.invalid_count", f"count deve estar entre 1 e {MAX_COUNT}")

    # 1) leitura
    async with ctx.session_factory() as session:
        project = await session.get(Project, project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        template = await get_active_template(session, "ideation", project_id)
        existing = await existing_titles(session, project_id)
        resolved = await SettingsService(session).resolve_for("ai", project_id)
        provider = await _registry(session, ctx).llm(project_id)
        variables: dict[str, Any] = {
            "language": project.language,
            "project_name": project.name,
            "niche": project.niche or "",
            "audience": project.audience or "",
            "tone_of_voice": project.tone_of_voice or "",
            "existing_titles": existing,
            "count": count,
        }
        system = render(template.system_prompt, variables)
        user = render(template.user_template, variables)
        temperature = float(resolved.values["temperature"])
        rate_key = provider_rate_key(resolved.values)
        timezone = project.timezone

    # 2) chamada ao provedor
    try:
        result = await provider.generate_structured(
            system=system, user=user, schema=IdeaBatch, temperature=temperature
        )
    except RateLimitedError as error:
        await _mark_rate_limited(ctx, rate_key, error.retry_after_s)
        raise RetryableError("provider.rate_limited", str(error)) from error
    except ProviderUnavailableError as error:
        raise RetryableError("provider.unavailable", str(error)) from error
    except ProviderAuthError as error:
        raise PermanentError("provider.auth", "chave recusada pelo provedor") from error
    except InvalidModelOutputError as error:
        raise PermanentError("provider.invalid_output", str(error)) from error

    # 3) escrita
    accepted, discarded = select_new_ideas(result.parsed.ideas, existing)
    used_provider = getattr(provider, "last_used", None) or provider.name
    async with ctx.session_factory() as session:
        for idea in accepted:
            session.add(_to_row(project_id, idea, ctx.job_id))
        await record_llm_usage(
            session, project_id, used_provider, result, ctx.job_id, today_in(timezone)
        )
        await session.commit()
    if ctx.event_bus is not None:
        ctx.event_bus.publish("idea.updated", {"inserted": len(accepted)}, project_id=project_id)
    return {"inserted": len(accepted), "discarded": discarded}


def _to_row(project_id: uuid.UUID, idea: IdeaOut, job_id: uuid.UUID) -> Idea:
    now: datetime = utcnow()
    return Idea(
        project_id=project_id,
        title=idea.title,
        angle=idea.angle,
        rationale=idea.rationale,
        keywords=list(idea.keywords),
        source="ai",
        score=Decimal(str(round(idea.score, 4))),
        status="new",
        created_by_job_id=job_id,
        created_at=now,
        updated_at=now,
    )
