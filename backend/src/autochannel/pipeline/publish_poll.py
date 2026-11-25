"""Job `publish.poll`: acompanha o processamento remoto depois do envio (F5-T15).

O TikTok e o Facebook terminam o upload antes de processar o vídeo. Sem este job a publicação
ficava no status do envio para sempre: sem link, e uma falha de processamento nunca aparecia.
O job consulta `Publisher.status`, preenche o link, marca `failed` quando a rede recusa e se
reenfileira (com `run_after`) enquanto estiver processando, até um prazo.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from autochannel.db.base import utcnow
from autochannel.db.models.publication import Publication
from autochannel.db.models.social_account import SocialAccount
from autochannel.jobs.errors import PermanentError, sanitize_error_message
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.pipeline import distribution_state, publish
from autochannel.pipeline import productions as production_service
from autochannel.publishers.account_ref import ref_of
from autochannel.publishers.base import UploadContext
from autochannel.publishers.registry import poll_rate_key

POLL_JOB = "publish.poll"
POLL_INTERVAL = timedelta(seconds=30)
POLL_DEADLINE = timedelta(minutes=30)
TIMEOUT_MESSAGE = "o processamento do vídeo na rede demorou demais; confira no painel da rede"
FINAL_STATUSES = frozenset({"failed", "cancelled"})


def poll_payload(publication_id: uuid.UUID, deadline: datetime, attempt: int) -> dict[str, Any]:
    return {
        "publication_id": str(publication_id),
        "deadline": deadline.isoformat(),
        "attempt": attempt,
    }


async def enqueue_poll(
    session: Any,
    publication: Publication,
    *,
    now: datetime,
    deadline: datetime | None = None,
    attempt: int = 0,
) -> None:
    """Enfileira a próxima consulta. Roda na sessão de quem chama (que faz o commit)."""
    limit = deadline or now + POLL_DEADLINE
    await enqueue(
        session,
        POLL_JOB,
        poll_payload(publication.id, limit, attempt),
        now=now,
        project_id=publication.project_id,
        run_after=now + POLL_INTERVAL,
        rate_key=poll_rate_key(publication.platform, publication.social_account_id),
        idempotency_key=f"publish-poll:{publication.id}:{attempt}",
    )


@job_handler(POLL_JOB)
async def poll_publication(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    publication_id = uuid.UUID(str(payload["publication_id"]))
    deadline = datetime.fromisoformat(str(payload["deadline"]))
    attempt = int(payload.get("attempt", 0))

    async with ctx.session_factory() as session:
        publication = await session.get(Publication, publication_id)
        if publication is None or not publication.external_id:
            return {"skipped": "sem envio para acompanhar"}
        if publication.status in FINAL_STATUSES:
            return {"skipped": publication.status}
        account = await session.get(SocialAccount, publication.social_account_id)
        if account is None:
            raise PermanentError("publish.stale", "conta sumiu")
        external_id = publication.external_id
        project_id = publication.project_id
        publisher = publish.publisher_for_account(account)
        account_ref = ref_of(account)  # a conta expira quando a sessão fecha
    # Fora da sessão: o refresh do token não segura o lock de escrita (F5-T28).
    token = await publish._access_token(None, ctx, account_ref)

    async def no_state(_state: dict[str, Any]) -> None:
        return None

    remote = await publisher.status(
        external_id, UploadContext(access_token=token, save_state=no_state)
    )
    now = utcnow()

    async with ctx.session_factory() as session:
        row = await session.get(Publication, publication_id)
        if row is None:
            return {"skipped": "publicação removida"}
        if remote.state == "failed":
            row.status = "failed"
            row.last_error = sanitize_error_message(
                remote.detail or "a rede recusou o vídeo ao processar"
            )
        elif remote.state == "done":
            if remote.url and not row.url:
                row.url = remote.url
        elif _aware(deadline) <= now:
            row.status = "failed"
            row.last_error = TIMEOUT_MESSAGE
        else:
            await enqueue_poll(
                session, row, now=now, deadline=_aware(deadline), attempt=attempt + 1
            )
        row.updated_at = now
        status = row.status
        production_id = row.production_id
        applied = None
        if status == "failed":
            # Uma falha tardia pode ser a última pendência da matriz (F5-T19).
            applied = await distribution_state.close_if_done(
                session, project_id=project_id, production_id=production_id, now=now
            )
        await session.commit()
        if applied is not None and ctx.event_bus is not None:
            production_service.publish_updated(ctx.event_bus, project_id, applied)
    if status == "failed":
        publish._announce(ctx, publication_id, project_id, "failed")
    return {"state": remote.state, "status": status}


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)
