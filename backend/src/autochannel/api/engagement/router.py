"""Caixa de entrada de comentários (F3-T07b): listar, aprovar a resposta e ignorar.

Rotas por projeto (`/projects/{project_id}/comments`): toda consulta é filtrada pelo projeto do
caminho. O envio nunca acontece aqui: aprovar só enfileira `engagement.send_reply`.
"""

import uuid
from datetime import datetime

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.audit.service import audit_request
from autochannel.db.base import utcnow
from autochannel.db.models.comment import Comment
from autochannel.db.models.comment_reply import CommentReply
from autochannel.db.models.publication import Publication
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import enqueue
from autochannel.pipeline.approvals import record_approval
from autochannel.pipeline.engagement import DRAFT_JOB, FLAGGED, SEND_JOB
from autochannel.pipeline.publish import RATE_KEY
from autochannel.providers.registry import llm_rate_key

router = APIRouter(prefix="/projects/{project_id}/comments", tags=["engagement"])

MAX_REPLY_CHARS = 280
STATUSES = ("new", "drafted", "approved", "replied", "ignored", "flagged")


class ReplyOut(BaseModel):
    id: uuid.UUID
    status: str
    draft_text: str
    final_text: str | None
    model: str
    sent_at: datetime | None
    last_error: str


class CommentOut(BaseModel):
    id: uuid.UUID
    publication_id: uuid.UUID
    author_name: str
    text: str  # texto puro: a UI nunca renderiza como HTML
    published_at: datetime
    like_count: int
    risk_flags: list[str]
    status: str
    reply: ReplyOut | None


class ApproveIn(BaseModel):
    # Texto editado pelo humano; sem ele, vai o rascunho da IA. Obrigatório em `flagged`.
    text: str | None = Field(default=None, max_length=MAX_REPLY_CHARS)
    confirm_flagged: bool = False


def _reply_out(row: CommentReply | None) -> ReplyOut | None:
    if row is None:
        return None
    return ReplyOut(
        id=row.id,
        status=row.status,
        draft_text=row.draft_text,
        final_text=row.final_text,
        model=row.model,
        sent_at=row.sent_at,
        last_error=row.last_error,
    )


async def _latest_replies(
    session: AsyncSession, comment_ids: list[uuid.UUID]
) -> dict[uuid.UUID, CommentReply]:
    if not comment_ids:
        return {}
    rows = (
        await session.scalars(
            select(CommentReply)
            .where(CommentReply.comment_id.in_(comment_ids))
            .order_by(CommentReply.created_at)
        )
    ).all()
    latest: dict[uuid.UUID, CommentReply] = {}
    for row in rows:
        latest[row.comment_id] = row  # a ordem crescente deixa a mais nova por último
    return latest


def _comment_out(comment: Comment, reply: CommentReply | None) -> CommentOut:
    return CommentOut(
        id=comment.id,
        publication_id=comment.publication_id,
        author_name=comment.author_name,
        text=comment.text,
        published_at=comment.published_at,
        like_count=comment.like_count,
        risk_flags=list(comment.risk_flags or []),
        status=comment.status,
        reply=_reply_out(reply),
    )


async def _comment_or_404(
    session: AsyncSession, project_id: uuid.UUID, comment_id: uuid.UUID
) -> Comment:
    comment = await session.get(Comment, comment_id)
    if comment is None or comment.project_id != project_id:
        raise DomainError(code="comment.not_found", title="Comentário não encontrado", status=404)
    return comment


@router.get("", response_model=list[CommentOut])
async def list_comments(
    session: SessionDep,
    context: ProjectContextDep,
    status: str | None = Query(
        default=None, pattern="^(new|drafted|approved|replied|ignored|flagged)$"
    ),
    platform: str | None = Query(default=None, pattern="^[a-z0-9_]{1,16}$"),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[CommentOut]:
    statement = (
        select(Comment)
        .where(Comment.project_id == context.project_id)
        .order_by(Comment.published_at.desc())
        .limit(limit)
    )
    if status is not None:
        statement = statement.where(Comment.status == status)
    if platform is not None:
        statement = statement.where(Comment.platform == platform)
    comments = (await session.scalars(statement)).all()
    replies = await _latest_replies(session, [comment.id for comment in comments])
    return [_comment_out(comment, replies.get(comment.id)) for comment in comments]


@router.post("/{comment_id}/actions/approve-reply", status_code=202)
async def approve_reply(
    comment_id: uuid.UUID,
    body: ApproveIn,
    session: SessionDep,
    context: ProjectContextDep,
    request: Request,
) -> JSONResponse:
    """Aprova a resposta e enfileira o envio. Comentário sinalizado pede texto humano."""
    comment = await _comment_or_404(session, context.project_id, comment_id)
    publication = await session.get(Publication, comment.publication_id)
    if publication is None:
        raise DomainError(
            code="publication.not_found", title="Publicação do comentário sumiu", status=409
        )
    if comment.status in ("approved", "replied"):
        # sem isto, um segundo clique criaria outra resposta e outro envio ao YouTube
        raise DomainError(
            code="comment.already_answered",
            title="Este comentário já foi aprovado ou respondido",
            status=409,
        )
    text = (body.text or "").strip()
    now = utcnow()

    if comment.status == FLAGGED or comment.risk_flags:
        if not body.confirm_flagged:
            raise DomainError(
                code="comment.flagged_confirmation_required",
                title="Comentário sinalizado: confirme que a resposta é sua",
                status=422,
            )
        if not text:
            raise DomainError(
                code="comment.human_text_required",
                title="Escreva a resposta: comentários sinalizados não têm rascunho da IA",
                status=422,
            )
        reply = CommentReply(
            project_id=context.project_id,
            comment_id=comment.id,
            draft_text="",
            final_text=text,
            model="",
            status="approved",
            created_at=now,
            updated_at=now,
        )
        session.add(reply)
    else:
        if comment.status != "drafted":
            raise DomainError(
                code="comment.not_drafted",
                title="Só comentários com rascunho podem ser aprovados",
                status=409,
            )
        draft = await session.scalar(
            select(CommentReply)
            .where(CommentReply.comment_id == comment.id, CommentReply.status == "draft")
            .order_by(CommentReply.created_at.desc())
            .limit(1)
        )
        if draft is None:
            raise DomainError(
                code="comment.draft_missing", title="Rascunho não encontrado", status=409
            )
        reply = draft
        reply.final_text = text or reply.draft_text
        reply.status = "approved"
        reply.updated_at = now
    reply.approved_by = "local"
    comment.status = "approved"
    comment.updated_at = now
    await session.flush()
    final_chars = len(reply.final_text or "")

    await record_approval(
        session,
        project_id=context.project_id,
        production_id=publication.production_id,
        stage="comment_reply",
        snapshot={"comment_id": str(comment.id), "reply_id": str(reply.id), "chars": final_chars},
    )
    await audit_request(
        session,
        request,
        action="comment.reply_approved",
        entity="comment",
        entity_id=str(comment.id),
        project_id=context.project_id,
        after={"reply_id": str(reply.id), "chars": final_chars},
    )
    job = await enqueue(
        session,
        SEND_JOB,
        {"reply_id": str(reply.id)},
        now=now,
        project_id=context.project_id,
        rate_key=RATE_KEY,
        idempotency_key=f"{SEND_JOB}:{reply.id}",
    )
    return JSONResponse(status_code=202, content={"reply_id": str(reply.id), "job_id": str(job.id)})


@router.post("/{comment_id}/actions/regenerate-draft", status_code=202)
async def regenerate_draft(
    comment_id: uuid.UUID, session: SessionDep, context: ProjectContextDep
) -> JSONResponse:
    """Pede outra sugestão de resposta. Só enfileira o rascunho; nada é enviado aqui.

    Comentário sinalizado nunca vai ao LLM (o job também confere). A chave de idempotência é
    nova a cada tentativa: o rascunho anterior só é descartado quando o novo chega.
    """
    comment = await _comment_or_404(session, context.project_id, comment_id)
    if comment.status == FLAGGED or comment.risk_flags:
        raise DomainError(
            code="comment.flagged_no_draft",
            title="Comentário sinalizado não tem sugestão da IA: escreva a resposta",
            status=409,
        )
    if comment.status != "drafted":
        raise DomainError(
            code="comment.not_drafted",
            title="Só comentários com rascunho podem ganhar outra sugestão",
            status=409,
        )
    now = utcnow()
    job = await enqueue(
        session,
        DRAFT_JOB,
        {"comment_id": str(comment.id), "regenerate": True},
        now=now,
        project_id=context.project_id,
        rate_key=await llm_rate_key(session, context.project_id),
        idempotency_key=f"{DRAFT_JOB}:{comment.id}:regen:{uuid.uuid4()}",
    )
    return JSONResponse(status_code=202, content={"job_id": str(job.id)})


@router.post("/{comment_id}/actions/ignore", response_model=CommentOut)
async def ignore_comment(
    comment_id: uuid.UUID, session: SessionDep, context: ProjectContextDep
) -> CommentOut:
    comment = await _comment_or_404(session, context.project_id, comment_id)
    if comment.status not in ("new", "drafted", "flagged"):
        raise DomainError(
            code="comment.not_ignorable",
            title="Este comentário já tem resposta ou foi ignorado",
            status=409,
        )
    comment.status = "ignored"
    comment.updated_at = utcnow()
    await session.flush()
    replies = await _latest_replies(session, [comment.id])
    return _comment_out(comment, replies.get(comment.id))
