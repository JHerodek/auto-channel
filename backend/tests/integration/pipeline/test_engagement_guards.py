"""Comentários (F3-T07): resposta ao comentário pai certo e idioma sem regras vai para revisão."""

import json
from typing import Any

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker
from tests.integration.pipeline.test_engagement import (
    _comment_json,
    _ctx,
    _patch_token,
    _seed,
    _threads_handler,
    _use_http,
    engine,  # noqa: F401  (fixture reutilizada)
)

from autochannel.audit.service import LOCAL_ACTOR_ID
from autochannel.db.base import utcnow
from autochannel.db.models.comment import Comment
from autochannel.db.models.comment_reply import CommentReply
from autochannel.db.models.job import Job
from autochannel.db.models.project import Project
from autochannel.pipeline import engagement


async def test_a_reply_to_a_reply_is_posted_under_the_top_level_comment(
    engine: AsyncEngine,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, publication_id = await _seed(factory)
    now = utcnow()
    async with factory() as session:
        comment = Comment(
            project_id=project_id,
            publication_id=publication_id,
            external_id="reply-9",
            parent_external_id="top-1",
            author_name="Fã",
            text="Obrigado!",
            published_at=now,
            risk_flags=[],
            status="approved",
            created_at=now,
            updated_at=now,
        )
        session.add(comment)
        await session.flush()
        reply = CommentReply(
            project_id=project_id,
            comment_id=comment.id,
            draft_text="rascunho",
            final_text="Eu que agradeço!",
            status="approved",
            approved_by=LOCAL_ACTOR_ID,
            created_at=now,
            updated_at=now,
        )
        session.add(reply)
        await session.commit()
        reply_id = reply.id
    _patch_token(monkeypatch)
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":  # consulta anti-duplicata
            return httpx.Response(200, json={"items": []})
        bodies.append(json.loads(request.read().decode()))
        return httpx.Response(200, json={"id": "reply-remote-1"})

    _use_http(monkeypatch, handler)

    await engagement.send_reply(
        _ctx(factory, project_id, engagement.SEND_JOB), {"reply_id": str(reply_id)}
    )

    assert bodies[0]["snippet"]["parentId"] == "top-1"


async def test_comments_in_a_language_without_rules_are_flagged_and_not_drafted(
    engine: AsyncEngine,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, _ = await _seed(factory)
    async with factory() as session:
        await session.execute(update(Project).where(Project.id == project_id).values(language="en"))
        await session.commit()
    _patch_token(monkeypatch)
    _use_http(monkeypatch, _threads_handler([_comment_json("c1", "I want to die")]))

    result = await engagement.fetch_comments(
        _ctx(factory, project_id, engagement.FETCH_JOB), {"project_id": str(project_id)}
    )

    assert result["flagged"] == 1
    async with factory() as session:
        row = (await session.scalars(select(Comment))).one()
        drafts = (await session.scalars(select(Job).where(Job.type == engagement.DRAFT_JOB))).all()
    assert row.status == "flagged"
    assert "unsupported_language" in row.risk_flags
    assert drafts == []
