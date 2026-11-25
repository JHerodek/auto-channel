"""Engajamento com comentários do YouTube (F3-T07a e F3-T07b).

Três jobs, sempre pela fila (ARQUITETURA §4.3, chamadas a APIs só dentro de job):
- `engagement.fetch_comments` {project_id}: coleta comentários novos das publicações do projeto,
  classifica o risco e enfileira `engagement.draft_reply` para os que não têm flag.
- `engagement.draft_reply` {comment_id}: rascunho por IA. Comentário com flag nunca chega ao LLM.
- `engagement.send_reply` {reply_id}: publica a resposta **aprovada** (nunca um rascunho).

Os jobs leem no banco, chamam a rede fora de qualquer transação aberta e só então gravam.
Os testes trocam `_access_token`, `_http_client` e `_llm_provider` por fakes.
"""

import re
import secrets
import unicodedata
import uuid
from datetime import timedelta
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.audit.service import record as audit_record
from autochannel.db.base import utcnow
from autochannel.db.models.comment import Comment
from autochannel.db.models.comment_reply import CommentReply
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.publication import Publication
from autochannel.db.models.social_account import SocialAccount
from autochannel.domain.project import ProjectStatus
from autochannel.jobs.errors import DeferredError, PermanentError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import JobContext, job_handler, today_in
from autochannel.pipeline.compliance import latest_seo
from autochannel.pipeline.engagement_risk import classify
from autochannel.pipeline.llm_calls import call_llm
from autochannel.providers.llm.port import LLMProvider
from autochannel.providers.llm.prompts.render import render
from autochannel.providers.llm.prompts.resolver import get_active_template
from autochannel.providers.llm.prompts.schemas import CommentReplyOut
from autochannel.providers.llm.usage import record_llm_usage
from autochannel.providers.registry import ProviderRegistry, llm_rate_key, provider_rate_key
from autochannel.publishers import quota
from autochannel.publishers.youtube.comments import (
    REQUEST_TIMEOUT,
    CommentsDisabledError,
    fetch_new_comments,
    find_own_reply,
    insert_reply,
)
from autochannel.publishers.youtube.tokens import access_token_for
from autochannel.publishers.youtube.upload import UploadAuth
from autochannel.secrets.kek import kek_from_env
from autochannel.secrets.service import CredentialService
from autochannel.settings.service import SettingsService

PLATFORM = "youtube"
FETCH_JOB = "engagement.fetch_comments"
UNREADABLE_FLAG = "unreadable"
DRAFT_JOB = "engagement.draft_reply"
SEND_JOB = "engagement.send_reply"
PUBLICATION_WINDOW_DAYS = 60
FLAGGED = "flagged"
ACCOUNT_CONNECTED = "connected"


def _http_client() -> httpx.AsyncClient:
    """Cliente HTTP dos jobs. Testes trocam esta função por um `MockTransport`."""
    return httpx.AsyncClient(timeout=REQUEST_TIMEOUT)


async def _access_token(session: AsyncSession, ctx: JobContext, account: SocialAccount) -> str:
    """Token de acesso da conta. Testes trocam esta função para não tocar no cofre."""
    if ctx.kek is None:
        raise PermanentError("engagement.no_kek", "cofre de credenciais não configurado")
    try:
        return await access_token_for(session, ctx.kek, account)
    except PermanentError as error:
        if error.code == "youtube.token_revoked":
            # Grava a conta revogada antes de o erro desfazer a sessão (a UI pede reconexão).
            await session.commit()
        raise


async def _llm_provider(
    session: AsyncSession, ctx: JobContext, project_id: uuid.UUID
) -> LLMProvider:
    """Provedor de LLM do projeto. Testes trocam esta função por um `FakeLLMProvider`."""
    kek = ctx.kek or kek_from_env("")
    return await ProviderRegistry(
        CredentialService(session, kek), SettingsService(session), allow_fake=ctx.allow_fake
    ).llm(project_id)


def _auth(ctx: JobContext, account_id: uuid.UUID, token: str) -> UploadAuth:
    """Token com renovação: um 401 pede outro access token ao cofre, pela conta."""

    async def renew() -> str:
        async with ctx.session_factory() as session:
            account = await session.get(SocialAccount, account_id)
            if account is None:
                raise PermanentError("engagement.account_unavailable", "conta do YouTube sumiu")
            fresh = await _access_token(session, ctx, account)
            await session.commit()
            return fresh

    return UploadAuth(token=token, renew=renew)


async def _reserve_quota(ctx: JobContext, project_id: uuid.UUID, operation: str) -> None:
    """Reserva a cota antes da chamada. Sem cota, adia o job até o reset diário (F1-T24b)."""
    async with ctx.session_factory() as session:
        decision = await quota.reserve(
            session,
            quota.YOUTUBE,
            operation,
            now=utcnow(),
            project_id=project_id,
            job_id=ctx.job_id,
        )
        await session.commit()
    if decision.allowed:
        return
    if decision.next_available_at is None:  # check() sempre devolve o horário quando nega
        raise PermanentError("quota.invalid_decision", "cota negada sem horário")
    raise DeferredError("quota.exhausted", decision.next_available_at, "cota diária esgotada")


_ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿­"))
_DOT_WORDS = re.compile(r"\s*(?:\[\s*\.\s*\]|\(\s*\.\s*\)|\{\s*\.\s*\}|\b(?:dot|ponto)\b)\s*")
_SHORTENERS = (
    "bit.ly",
    "tinyurl",
    "t.me",
    "wa.me",
    "goo.gl",
    "ow.ly",
    "is.gd",
    "cutt.ly",
    "rb.gy",
    "linktr.ee",
    "shorturl",
    "t.co",
)
_TLDS = (
    "com|net|org|br|io|co|me|ly|gl|app|link|xyz|info|biz|tv|ai|dev|site|online|shop|store|club|"
    "top|live|vip|cc|ws|gg|page|click|one|us|uk|pt|ru|tk|ml|ga|cf|gq|ink|icu|cyou|fun|pro|"
    "digital|world|today|email|win|bet|casino|loan"
)
_BARE_DOMAIN = re.compile(rf"\b[a-z0-9][a-z0-9-]*\.(?:{_TLDS})\b")
_SCHEME_OR_WWW = re.compile(r"(?:https?|ftp)\s*:\s*//|\bwww\s*\.")
_PHONE = re.compile(r"(?:\+?\d[\s().-]?){8,}")


def _contains_link_or_contact(text: str) -> bool:
    """Link, domínio solto (bit.ly/x, site.com.br) ou telefone, mesmo com ofuscação simples."""
    folded = unicodedata.normalize("NFKC", text).translate(_ZERO_WIDTH).lower()
    folded = _DOT_WORDS.sub(".", folded)
    folded = re.sub(r"\s*\.\s*(?=[a-z0-9])", ".", folded)  # "bit . ly" -> "bit.ly"
    if _SCHEME_OR_WWW.search(folded) or _BARE_DOMAIN.search(folded):
        return True
    if any(short in folded for short in _SHORTENERS):
        return True
    return _PHONE.search(folded) is not None


def _reply_problems(text: str) -> list[str]:
    """Regras do rascunho além do esquema: sem links nem contatos (o canal não os envia por IA)."""
    problems: list[str] = []
    if _contains_link_or_contact(text):
        problems.append("o rascunho não pode conter links, domínios ou telefones")
    return problems


# --------------------------------------------------------------------------------------------
# engagement.fetch_comments
# --------------------------------------------------------------------------------------------


@job_handler(FETCH_JOB)
async def fetch_comments(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    project_id = uuid.UUID(str(payload["project_id"]))
    async with ctx.session_factory() as session:
        project = await session.get(Project, project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        if project.status != ProjectStatus.ACTIVE:
            return {"skipped": "project_not_active"}
        since = utcnow() - timedelta(days=PUBLICATION_WINDOW_DAYS)
        targets = (
            await session.execute(
                select(
                    Publication.id,
                    Publication.social_account_id,
                    Publication.external_id,
                ).where(
                    Publication.project_id == project_id,
                    Publication.platform == PLATFORM,
                    Publication.status == "uploaded",
                    Publication.comments_disabled.is_(False),
                    Publication.external_id.is_not(None),
                    Publication.updated_at >= since,
                )
            )
        ).all()

    # Cota esgotada (DeferredError) interrompe a varredura: o já gravado segue e o resto
    # espera o próximo reset. Falha definitiva de uma conta não derruba as outras publicações.
    totals: dict[str, Any] = {"new": 0, "flagged": 0, "errors": []}
    for publication_id, account_id, video_id in targets:
        try:
            new, flagged = await _collect_publication(
                ctx, project_id, publication_id, account_id, str(video_id)
            )
        except PermanentError as error:
            totals["errors"].append(error.code)
            continue
        totals["new"] += new
        totals["flagged"] += flagged
    return totals


async def _collect_publication(
    ctx: JobContext,
    project_id: uuid.UUID,
    publication_id: uuid.UUID,
    account_id: uuid.UUID,
    video_id: str,
) -> tuple[int, int]:
    """Coleta, classifica e grava os comentários novos de uma publicação: (novos, sinalizados)."""
    async with ctx.session_factory() as session:
        account = await session.get(SocialAccount, account_id)
        if account is None or account.status != ACCOUNT_CONNECTED:
            raise PermanentError("engagement.account_unavailable", "conta do YouTube indisponível")
        known = set(
            (
                await session.scalars(
                    select(Comment.external_id).where(Comment.publication_id == publication_id)
                )
            ).all()
        )
        token = await _access_token(session, ctx, account)
        own_channel = account.external_account_id
        project = await session.get(Project, project_id)
        language = project.language if project is not None else ""  # sem idioma: fail-closed
        await session.commit()

    auth = _auth(ctx, account_id, token)

    async def before_page() -> None:
        await _reserve_quota(ctx, project_id, "commentThreads.list")

    try:
        async with _http_client() as client:
            records = await fetch_new_comments(
                client, auth, video_id, known, before_page=before_page
            )
    except CommentsDisabledError:
        async with ctx.session_factory() as session:
            publication = await session.get(Publication, publication_id)
            if publication is not None:
                publication.comments_disabled = True
                publication.updated_at = utcnow()
            await session.commit()
        return 0, 0

    new_count = 0
    flagged_count = 0
    async with ctx.session_factory() as session:
        now = utcnow()
        for record in records:
            if record.author_external_id and record.author_external_id == own_channel:
                continue  # respostas do próprio canal não voltam para a caixa de entrada
            # Empty text (YouTube omits textOriginal for third parties; be224ca): review, no draft.
            flags = classify(record.text, language) if record.text.strip() else [UNREADABLE_FLAG]
            comment = Comment(
                project_id=project_id,
                publication_id=publication_id,
                platform=PLATFORM,
                external_id=record.external_id,
                parent_external_id=record.parent_external_id,
                author_name=record.author_name,
                author_external_id=record.author_external_id,
                text=record.text,
                published_at=record.published_at,
                like_count=record.like_count,
                risk_flags=flags,
                status=FLAGGED if flags else "new",
                created_at=now,
                updated_at=now,
            )
            session.add(comment)
            await session.flush()
            new_count += 1
            if flags:
                flagged_count += 1
                continue
            # Sem flag: rascunho por IA. Com flag nunca há chamada ao LLM (F3-T07a/b).
            await enqueue(
                session,
                DRAFT_JOB,
                {"comment_id": str(comment.id)},
                now=now,
                project_id=project_id,
                rate_key=await llm_rate_key(session, project_id),
                idempotency_key=f"{DRAFT_JOB}:{comment.id}",
            )
        await session.commit()
    if new_count and ctx.event_bus is not None:
        ctx.event_bus.publish(
            "comment.updated",
            {"publication_id": str(publication_id), "new": new_count, "flagged": flagged_count},
            project_id=project_id,
        )
    return new_count, flagged_count


# --------------------------------------------------------------------------------------------
# engagement.draft_reply
# --------------------------------------------------------------------------------------------


@job_handler(DRAFT_JOB)
async def draft_reply(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    comment_id = uuid.UUID(str(payload["comment_id"]))
    # "Nova sugestão": o humano pede outro rascunho de um comentário já rascunhado.
    regenerate = bool(payload.get("regenerate"))
    open_statuses = ("new", "drafted") if regenerate else ("new",)
    async with ctx.session_factory() as session:
        comment = await session.get(Comment, comment_id)
        if comment is None:
            raise PermanentError("comment.not_found", "comentário não existe")
        # Regra de ouro (F3-T07a): comentário com flag nunca recebe rascunho nem chama o LLM.
        if comment.risk_flags or comment.status == FLAGGED:
            return {"skipped": "risk"}
        if comment.status not in open_statuses:
            return {"skipped": comment.status}  # reexecução: já há rascunho
        publication = await session.get(Publication, comment.publication_id)
        if publication is None:
            raise PermanentError("publish.stale", "publicação sumiu")
        production = await session.get(Production, publication.production_id)
        project = await session.get(Project, comment.project_id)
        if production is None or project is None:
            raise PermanentError("project.not_found", "produção ou projeto sumiu")
        seo = await latest_seo(session, production.id)
        template = await get_active_template(session, "comment_reply", project.id)
        resolved = await SettingsService(session).resolve_for("ai", project.id)
        provider = await _llm_provider(session, ctx, project.id)
        variables: dict[str, Any] = {
            "language": project.language,
            "project_name": project.name,
            "video_title": seo.title if seo is not None else production.working_title,
            "comment_text": comment.text,
            # Delimitador imprevisível por chamada: o comentário não consegue "fechar" o bloco.
            "delimiter": f"COMENTARIO-{secrets.token_hex(8)}",
        }
        system = render(template.system_prompt, variables)
        user = render(template.user_template, variables)
        temperature = float(resolved.values["temperature"])
        rate_key = provider_rate_key(resolved.values)
        timezone = project.timezone
        project_id, text_comment_id = project.id, comment.id

    result = await call_llm(
        ctx,
        rate_key,
        provider.generate_structured(
            system=system, user=user, schema=CommentReplyOut, temperature=temperature
        ),
    )
    text = result.parsed.reply_text.strip()
    problems = _reply_problems(text)
    if problems:
        raise PermanentError("reply.invalid", "; ".join(problems))
    used = getattr(provider, "last_used", None) or provider.name

    async with ctx.session_factory() as session:
        comment = await session.get(Comment, text_comment_id)
        if comment is None or comment.status not in open_statuses or comment.risk_flags:
            return {"skipped": "changed"}  # ninguém mexe no comentário enquanto o LLM responde
        now = utcnow()
        if regenerate:
            # O rascunho anterior sai de cena: só o mais novo pode ser aprovado.
            old = await session.scalars(
                select(CommentReply).where(
                    CommentReply.comment_id == comment.id, CommentReply.status == "draft"
                )
            )
            for previous in old:
                previous.status = "discarded"
                previous.updated_at = now
        session.add(
            CommentReply(
                project_id=project_id,
                comment_id=comment.id,
                draft_text=text,
                final_text=None,
                model=result.model,
                status="draft",
                created_at=now,
                updated_at=now,
            )
        )
        comment.status = "drafted"
        comment.updated_at = now
        await record_llm_usage(session, project_id, used, result, ctx.job_id, today_in(timezone))
        await session.commit()
    return {"comment_id": str(text_comment_id), "chars": len(text)}


# --------------------------------------------------------------------------------------------
# engagement.send_reply
# --------------------------------------------------------------------------------------------


@job_handler(SEND_JOB)
async def send_reply(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    reply_id = uuid.UUID(str(payload["reply_id"]))

    # 1) leitura: só resposta aprovada; idempotência pelo `external_id` já gravado
    async with ctx.session_factory() as session:
        reply = await session.get(CommentReply, reply_id)
        if reply is None:
            raise PermanentError("reply.not_found", "resposta não existe")
        if reply.external_id:
            return {"cached": True, "external_id": reply.external_id}
        if reply.status != "approved":
            # Nunca envia rascunho: sem aprovação humana, não há envio.
            raise PermanentError("reply.not_approved", "só respostas aprovadas são enviadas")
        text = (reply.final_text or "").strip()
        if not text:
            raise PermanentError("reply.empty", "a resposta aprovada não tem texto")
        comment = await session.get(Comment, reply.comment_id)
        if comment is None:
            raise PermanentError("comment.not_found", "comentário não existe")
        if comment.risk_flags and reply.draft_text:
            # Comentário sinalizado só responde com texto escrito por humano (F3-T07b).
            raise PermanentError(
                "reply.flagged_needs_human", "comentário sinalizado sem texto humano"
            )
        publication = await session.get(Publication, comment.publication_id)
        account = (
            await session.get(SocialAccount, publication.social_account_id)
            if publication is not None
            else None
        )
        if account is None or account.status != ACCOUNT_CONNECTED:
            reply.status = "failed"
            reply.last_error = "conta do YouTube indisponível; reconecte o canal"
            reply.updated_at = utcnow()
            await session.commit()
            raise PermanentError("engagement.account_unavailable", reply.last_error)
        token = await _access_token(session, ctx, account)
        project_id = reply.project_id
        account_id = account.id
        own_channel_id = account.external_account_id
        # resposta a uma resposta: o YouTube só aceita o comentário de nível superior como pai
        parent_id = comment.parent_external_id or comment.external_id
        await session.commit()

    # 2) cota e envio (50 unidades); falha definitiva marca a resposta como `failed`
    auth = _auth(ctx, account_id, token)
    try:
        async with _http_client() as client:
            # Antes de (re)enviar: se a resposta HTTP anterior se perdeu, ela pode já estar no ar.
            await _reserve_quota(ctx, project_id, "comments.list")
            try:
                external_id = await find_own_reply(
                    client,
                    auth,
                    parent_id,
                    own_channel_id,
                    text,
                    before_next_page=lambda: _reserve_quota(ctx, project_id, "comments.list"),
                )
            except PermanentError:  # a consulta é só proteção: sem ela, segue o envio normal
                external_id = None
            if external_id is None:
                await _reserve_quota(ctx, project_id, "comments.insert")
                external_id = await insert_reply(client, auth, parent_id, text)
    except PermanentError as error:
        # Falha definitiva: a resposta vira `failed` com o motivo. Erro de rede fica `approved`
        # (RetryableError sobe sem mexer) e o próximo ciclo tenta de novo.
        async with ctx.session_factory() as session:
            row = await session.get(CommentReply, reply_id)
            if row is not None:
                row.status = "failed"
                row.last_error = str(error)[:500]
                row.updated_at = utcnow()
                await session.commit()
        raise

    # 3) grava o envio e a auditoria (sem o texto completo: só o tamanho)
    async with ctx.session_factory() as session:
        reply = await session.get(CommentReply, reply_id)
        if reply is None:
            raise PermanentError("reply.not_found", "resposta sumiu durante o envio")
        comment = await session.get(Comment, reply.comment_id)
        now = utcnow()
        reply.status = "sent"
        reply.external_id = external_id
        reply.sent_at = now
        reply.last_error = ""
        reply.updated_at = now
        if comment is not None:
            comment.status = "replied"
            comment.updated_at = now
        await audit_record(
            session,
            actor_type="system",
            actor_id=None,
            project_id=project_id,
            action="comment.reply_sent",
            entity="comment",
            entity_id=str(reply.comment_id),
            now=now,
            after={"reply_id": str(reply_id), "chars": len(text)},
        )
        await session.commit()
    return {"external_id": external_id}
