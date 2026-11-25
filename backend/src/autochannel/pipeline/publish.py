"""Jobs `publish.schedule` e `publish.upload` (F1-T24a).

Fluxo: `schedule` (REVIEW→SCHEDULED) enfileira `publish.schedule`, que cria a publicação, confere
a conformidade e aplica `start_publish` (→ PUBLISHING), que enfileira `publish.upload`. Esse envia
o arquivo, grava `external_id` e aplica `published`. Um `external_id` já gravado faz o upload não
repetir (idempotência). Sem auditoria aprovada da API, o YouTube trava o vídeo como privado: a
publicação fica `private_unaudited` com aviso, e a exportação manual (F1-T25) continua disponível.
"""

import asyncio
import contextlib
import dataclasses
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NoReturn
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.publication import Publication
from autochannel.db.models.render import Render
from autochannel.db.models.series import Series
from autochannel.db.models.social_account import SocialAccount
from autochannel.db.models.thumbnail import Thumbnail
from autochannel.domain.compliance import CheckStatus
from autochannel.domain.distribution import FORMAT_RULES
from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import (
    DeferredError,
    PermanentError,
    RetryableError,
    sanitize_error_message,
)
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.pipeline import distribution_state
from autochannel.pipeline import productions as production_service
from autochannel.pipeline.compliance import compliance_report, latest_seo
from autochannel.pipeline.seo import with_ai_notice
from autochannel.publishers import meta_tokens, quota
from autochannel.publishers.account_ref import TokenAccount, ref_of
from autochannel.publishers.base import PublicationInput, Publisher, UploadContext, VideoInfo
from autochannel.publishers.registry import default_registry
from autochannel.publishers.tiktok import tokens as tiktok_tokens
from autochannel.publishers.youtube.playlists import add_video, ensure_playlist
from autochannel.publishers.youtube.tokens import access_token_for
from autochannel.publishers.youtube.upload import UploadAuth
from autochannel.storage.assets import probe_media
from autochannel.storage.local import LocalStorage

FORMAT = "long"
PLATFORM = "youtube"
RATE_KEY = "youtube:default"  # TODO(F1-T24b): chave por projeto do Google Cloud
PLAYLIST_JOB = "publish.playlist"  # F3-T08: vídeo na playlist da série (auto_playlist)
# TODO(F1-T30): a auditoria aprovada vira configuração real; por ora vem da conta (padrão: não).
AUDIT_FLAG = "api_audit_approved"
ACCOUNT_DISCONNECTED = "disconnected"
QUOTA_RESERVED_KEY = "quota_reserved"
NETWORK_LABELS = {"tiktok": "TikTok", "instagram": "Instagram", "facebook": "Facebook", "x": "X"}
DISCONNECTED_MESSAGE = "a conta do YouTube foi desconectada; reconecte o canal para publicar"


def publisher_for(platform: str) -> Publisher:
    """Escolhe o publicador pelo registro (F5-T01). Testes trocam esta função."""
    try:
        return default_registry().get(platform)
    except DomainError as error:
        raise PermanentError(
            "publish.platform", f"plataforma sem publicador: {platform}"
        ) from error


def publisher_for_account(account: SocialAccount) -> Publisher:
    """Publicador da conta (F5-T14). Quem não depende de dados da conta usa `publisher_for`."""
    registry = default_registry()
    if account.platform in registry.account_bound_platforms():
        try:
            return registry.get_for_account(
                account.platform,
                external_account_id=account.external_account_id,
                extra=account.extra,
            )
        except DomainError as error:
            raise PermanentError(
                "publish.platform", f"plataforma sem publicador: {account.platform}"
            ) from error
    return publisher_for(account.platform)


def variants_for(platform: str, format_: str) -> tuple[str, ...]:
    """Variantes de render aceitas por (plataforma, formato), em ordem de preferência."""
    for rule_platform, rule_format, variants in FORMAT_RULES:
        if rule_platform == platform and rule_format == format_:
            return variants
    return ()


async def _render_for(
    session: AsyncSession, production_id: uuid.UUID, variants: tuple[str, ...]
) -> Render | None:
    """Render pronto mais recente, na primeira variante aceita pelo formato."""
    for variant in variants:
        render = await session.scalar(
            select(Render)
            .where(
                Render.production_id == production_id,
                Render.status == "done",
                Render.variant == variant,
            )
            .order_by(Render.version.desc())
            .limit(1)
        )
        if render is not None:
            return render
    return None


async def _access_token(
    session: AsyncSession | None, ctx: JobContext, account: TokenAccount
) -> str:
    """Token de acesso da conta. Testes trocam esta função para não tocar no cofre.

    Com `session=None` o provedor abre sessões curtas próprias (cofre, HTTP, gravação) e não
    segura o lock de escrita do SQLite durante a rede (F5-T28): é o modo do envio e do
    acompanhamento. Com uma sessão, usa a de quem chama, que controla a transação.
    """
    if account.status == ACCOUNT_DISCONNECTED:
        raise PermanentError("publish.account_disconnected", DISCONNECTED_MESSAGE)
    provider = _token_providers().get(account.platform)
    if provider is None:
        # Rede sem provedor de token (o X segue desativado): falha clara, nada é enviado.
        raise PermanentError(
            "publish.no_token_provider",
            f"a conexão com {account.platform} ainda não está disponível",
        )
    if ctx.kek is None:
        raise PermanentError("publish.no_kek", "cofre de credenciais não configurado")
    try:
        if session is None:
            return await provider(None, ctx.kek, account, session_factory=ctx.session_factory)
        return await provider(session, ctx.kek, account)
    except PermanentError as error:
        if session is not None and error.code.endswith("token_revoked"):
            # A conta foi marcada como revogada: grava antes de o erro desfazer a sessão,
            # para a UI pedir a reconexão. Sem sessão de quem chama, o provedor já gravou.
            await session.commit()
        raise


TokenProvider = Callable[..., Awaitable[str]]


def _token_providers() -> dict[str, TokenProvider]:
    """Provedor de token por plataforma (F5-T14). Uma entrada por rede, sem `if` espalhado."""
    return {
        "youtube": access_token_for,
        "tiktok": tiktok_tokens.access_token_for,
        "instagram": meta_tokens.instagram_access_token,
        "facebook": meta_tokens.facebook_access_token,
    }


def _audited(account: SocialAccount) -> bool:
    return bool(account.extra.get(AUDIT_FLAG, False))


async def _connected_youtube_account(session: AsyncSession, project_id: uuid.UUID) -> SocialAccount:
    account = await session.scalar(
        select(SocialAccount)
        .where(
            SocialAccount.project_id == project_id,
            SocialAccount.platform == PLATFORM,
            SocialAccount.status == "connected",
        )
        .order_by(SocialAccount.connected_at)
        .limit(1)
    )
    if account is None:
        raise PermanentError("publish.no_account", "conecte uma conta do YouTube antes de publicar")
    return account


@job_handler("publish.schedule")
async def schedule_publication(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    production_id = uuid.UUID(str(payload["production_id"]))
    publish_at = (
        datetime.fromisoformat(str(payload["publish_at"])) if payload.get("publish_at") else None
    )
    async with ctx.session_factory() as session:
        production = await session.get(Production, production_id)
        if production is None:
            raise PermanentError("production.not_found", "produção não existe")
        project = await session.get(Project, production.project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        report = await compliance_report(session, production, project)
        if report.blocking:
            failing = [item.code for item in report.items if item.status is CheckStatus.FAIL]
            raise PermanentError("compliance.blocking", f"conformidade reprovada: {failing}")
        account = await _connected_youtube_account(session, project.id)

        publication = await session.scalar(
            select(Publication).where(
                Publication.production_id == production_id,
                Publication.social_account_id == account.id,
                Publication.format == FORMAT,
            )
        )
        now = utcnow()
        if publication is None:
            publication = Publication(
                project_id=project.id,
                production_id=production_id,
                social_account_id=account.id,
                platform=account.platform,
                format=FORMAT,
                status="queued",
                scheduled_at=publish_at,
                use_native_schedule=True,
                created_at=now,
                updated_at=now,
            )
            session.add(publication)
            await session.flush()
        publication_id = publication.id
        project_id = project.id
        # Já iniciada (reexecução): a publicação existente segue e nada é duplicado.
        with contextlib.suppress(DomainError):
            await production_service.apply_event(
                session,
                project_id=project_id,
                production_id=production_id,
                event="start_publish",
                now=now,
                actor_type="system",
                # O job `publish.upload` precisa saber qual publicação enviar.
                job_payload={"publication_id": str(publication_id)},
            )
        await session.commit()
    return {"publication_id": str(publication_id)}


async def _thumbnail_path(
    session: AsyncSession, storage: LocalStorage, production_id: uuid.UUID
) -> Path | None:
    thumbnail = await session.scalar(
        select(Thumbnail).where(
            Thumbnail.production_id == production_id,
            Thumbnail.is_selected.is_(True),
        )
    )
    if thumbnail is None or thumbnail.asset_id is None:
        return None
    asset = await session.get(Asset, thumbnail.asset_id)
    return storage.local_path(asset.storage_key) if asset is not None else None


OPEN_STATUSES = frozenset({"queued", "uploading"})


@job_handler("publish.upload")
async def upload_publication(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    """Envia a publicação. Falha permanente nunca deixa a publicação em `queued` (F5-T18)."""
    try:
        return await _upload_publication(ctx, payload)
    except PermanentError as error:
        await _fail_if_open(ctx, uuid.UUID(str(payload["publication_id"])), str(error))
        raise


async def _fail_if_open(ctx: JobContext, publication_id: uuid.UUID, message: str) -> None:
    """Marca `failed` só se a publicação ainda está aberta: não desfaz envio nem cancelamento."""
    async with ctx.session_factory() as session:
        row = await session.get(Publication, publication_id)
        if row is None or row.status not in OPEN_STATUSES:
            return
    await _mark(ctx, publication_id, status="failed", error=message)


async def _upload_publication(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    publication_id = uuid.UUID(str(payload["publication_id"]))
    if ctx.storage_root is None:
        raise PermanentError("storage.not_configured", "raiz do storage não configurada")
    storage = LocalStorage(ctx.storage_root)

    # 1) leitura: idempotência, insumos e token
    async with ctx.session_factory() as session:
        publication = await session.get(Publication, publication_id)
        if publication is None:
            raise PermanentError("publication.not_found", "publicação não existe")
        if publication.external_id:
            # Retentativa depois do envio: garante a playlist (idempotente) caso o processo tenha
            # caído antes de enfileirar.
            await _enqueue_playlist(session, publication)
            await session.commit()
            return {"cached": True, "external_id": publication.external_id}
        production = await session.get(Production, publication.production_id)
        account = await session.get(SocialAccount, publication.social_account_id)
        if (
            production is None
            or account is None
            or production.project_id != publication.project_id
            or account.project_id != publication.project_id
        ):
            # Defesa em profundidade: produção e conta precisam ser do mesmo projeto da publicação.
            raise PermanentError("publish.stale", "produção ou conta sumiu")
        if account.status == ACCOUNT_DISCONNECTED:
            # Agendamento pendente de uma conta desconectada: falha clara, sem tocar no cofre.
            await session.rollback()  # libera a trava de escrita antes de gravar em outra sessão
            await _mark(ctx, publication_id, status="failed", error=DISCONNECTED_MESSAGE)
            raise PermanentError("publish.account_disconnected", DISCONNECTED_MESSAGE)
        platform = publication.platform
        publisher = publisher_for_account(account)
        render = await _render_for(
            session, production.id, variants_for(platform, publication.format)
        )
        if render is None or render.output_asset_id is None:
            raise PermanentError("publish.no_render", "não há render pronto para publicar")
        video = await session.get(Asset, render.output_asset_id)
        if video is None:
            raise PermanentError("publish.no_render", "o arquivo do render sumiu")
        seo = await latest_seo(session, production.id, platform=platform)
        if seo is None:
            raise PermanentError("publish.no_seo", "gere o SEO antes de publicar")
        thumbnail = await _thumbnail_path(session, storage, production.id)
        # Só o YouTube tem a auditoria da API como flag da conta (F1-T30).
        audited = _audited(account) if platform == PLATFORM else True
        scheduled = publication.scheduled_at
        publish_at = (
            _as_utc(scheduled)
            if scheduled is not None
            and publication.use_native_schedule
            and audited
            and publisher.capabilities.native_schedule
            else None
        )
        if publish_at is not None and publish_at <= utcnow():
            raise PermanentError("publish.schedule_in_past", "o horário agendado já passou")
        # `quota_reserved` marca que a cota do YouTube já foi reservada numa tentativa anterior que
        # falhou antes de existir estado de retomada; não é estado do publicador.
        saved_state = dict(publication.upload_state or {})
        already_reserved = bool(saved_state.pop(QUOTA_RESERVED_KEY, False))
        resume_state = saved_state or None
        # A declaração vem das respostas de conformidade (versão atual do YouTube), não do SEO da
        # rede, que pode ter sido gerado antes de o usuário mudar a resposta (F5-T16).
        answers = await latest_seo(session, production.id)
        synthetic = bool((answers or seo).synthetic_content)
        # Nas redes sem campo de divulgação conferido, o aviso de IA vai na legenda.
        caption = (
            seo.description
            if platform == PLATFORM
            else with_ai_notice(seo.description, synthetic, seo.language)
        )
        video_path = storage.local_path(video.storage_key)
        account_id, production_id, project_id = account.id, production.id, production.project_id
        account_ref = ref_of(account)  # a conta expira com o `rollback` abaixo
        pub_input = PublicationInput(
            video_path=video_path,
            external_account_id=account.external_account_id,
            title=seo.title,
            description=seo.description,
            tags=list(seo.tags),
            thumbnail_path=thumbnail,
            language=seo.language,
            made_for_kids=seo.made_for_kids,
            synthetic_content=synthetic,
            publish_at=publish_at,
            caption=caption,
            storage_root=storage.root,
        )
        # Solta a trava de escrita: o SQLite abre `BEGIN IMMEDIATE` em toda transação, e o refresh
        # do token, o ffprobe e a validação abaixo não podem segurá-la (F5-T22).
        await session.rollback()

    # 2) sem transação aberta: token (sessões curtas do provedor), medição do arquivo e validação
    # O token vem antes da cota: se o acesso foi revogado, nada é reservado.
    token = await _access_token(None, ctx, account_ref)
    pub_input = dataclasses.replace(pub_input, video_info=await _video_info(video_path, platform))
    problems = await publisher.validate(pub_input)
    if problems:
        # Validação roda antes de gastar cota ou rede (F5-T01).
        message = f"publicação recusada antes do envio: {', '.join(problems)}"
        await _mark(ctx, publication_id, status="failed", error=message)
        raise PermanentError("publish.invalid", message)

    # 3) sessão curta: confere que nada mudou, reserva a cota e marca `uploading`
    async with ctx.session_factory() as session:
        publication = await session.get(Publication, publication_id)
        if (
            publication is None
            or publication.external_id
            or publication.status not in OPEN_STATUSES
        ):
            # Cancelada ou já enviada enquanto o token e o arquivo eram lidos: não envia nada.
            # `uploading` passa: é o que fica de uma tentativa anterior que morreu no meio.
            return {"skipped": "a publicação mudou antes do envio"}
        account_rule = quota.ACCOUNT_RULES.get(platform)
        if resume_state is None and account_rule is not None:
            # F5-T10: cota por conta social, na janela da regra. Adiar não gasta tentativa.
            # O uso é a própria publicação: ao mudar para `uploading` ela já ocupa a cota.
            rule_project_id, rule_account_id = project_id, account_id
            decision = quota.check_instants(
                account_rule,
                await quota.account_uses(session, rule_account_id, publication_id),
                "publish",
                utcnow(),
            )
            if not decision.allowed and decision.next_available_at is not None:
                await session.rollback()
                await _defer_for_quota(
                    ctx,
                    publication_id,
                    rule_project_id,
                    decision.next_available_at,
                    platform=platform,
                )
            if not decision.allowed:
                raise PermanentError("quota.invalid_decision", "cota negada sem horário")
        if resume_state is None and platform == PLATFORM and not already_reserved:
            # Upload novo: a cota é reservada antes de enviar. Retomadas já a reservaram.
            # O id do projeto é lido antes de qualquer rollback (que expira os objetos).
            quota_project_id = project_id
            operations = ["videos.insert"] + (["thumbnails.set"] if thumbnail else [])
            for operation in operations:
                decision = await quota.reserve(
                    session,
                    quota.YOUTUBE,
                    operation,
                    now=utcnow(),
                    project_id=quota_project_id,
                    job_id=ctx.job_id,
                )
                if not decision.allowed and decision.next_available_at is not None:
                    await session.rollback()
                    await _defer_for_quota(
                        ctx, publication_id, quota_project_id, decision.next_available_at
                    )
                if not decision.allowed:
                    raise PermanentError("quota.invalid_decision", "cota negada sem horário")
        if platform == PLATFORM and resume_state is None:
            # Gravado na mesma transação da reserva: retry transitório não reserva de novo.
            publication.upload_state = {QUOTA_RESERVED_KEY: True}
        if resume_state is None:
            # Envio novo ocupa a cota agora; uma retomada mantém o instante original (F5-T22).
            publication.quota_consumed_at = utcnow()
        publication.status = "uploading"
        publication.updated_at = utcnow()
        await session.commit()
        _announce(ctx, publication_id, project_id, "uploading")

    async def save_state(state: dict[str, Any]) -> None:
        async with ctx.session_factory() as session:
            row = await session.get(Publication, publication_id)
            if row is not None:
                row.upload_state = dict(state)
                row.updated_at = utcnow()
                await session.commit()

    async def renew() -> str:
        async with ctx.session_factory() as session:
            fresh = await session.get(SocialAccount, account_id)
            if fresh is None:
                raise PermanentError("publish.stale", "conta sumiu")
            return await _access_token(session, ctx, fresh)

    upload_ctx = UploadContext(
        access_token=token,
        save_state=save_state,
        resume_state=resume_state,
        refresh_access_token=renew,
    )

    try:
        result = await publisher.upload(pub_input, upload_ctx)
    except RetryableError as error:
        await _mark(ctx, publication_id, status="queued", error=str(error))
        raise
    except PermanentError as error:
        await _mark(ctx, publication_id, status="failed", error=str(error))
        raise

    # 2) grava o resultado e aplica `published`
    async with ctx.session_factory() as session:
        row = await session.get(Publication, publication_id)
        if row is None:
            raise PermanentError("publication.not_found", "publicação não existe")
        row.external_id = result.external_id
        row.url = result.url
        row.quota_units_used = result.quota_units_used
        row.upload_state = None
        if publish_at is not None:
            row.status = "scheduled_remote"  # o YouTube publica sozinho em `publishAt`
        elif result.privacy == "SELF_ONLY":
            row.status = "private_unaudited"  # SELF_ONLY até a auditoria da rede
        elif not audited:
            row.status = "private_unaudited"  # sem auditoria da API o vídeo fica privado
        else:
            row.status = "uploaded"
        warnings = []
        if not audited:
            warnings.append("sem auditoria da API: o vídeo fica privado no YouTube")
        if result.privacy == "SELF_ONLY":
            label = NETWORK_LABELS.get(platform, platform)
            warnings.append(f"privado (SELF_ONLY) até a auditoria do {label}")
        if result.thumbnail_error:
            warnings.append(result.thumbnail_error)
        row.last_error = sanitize_error_message("; ".join(warnings))
        # Ponto de partida do analytics (F4-T01): o vídeo entra no ar agora, ou em `publishAt`.
        if row.status == "uploaded":
            row.published_at = utcnow()
        elif row.status == "scheduled_remote":
            row.published_at = publish_at
        row.updated_at = utcnow()
        final_status = row.status
        now = utcnow()
        # F5-T19: a produção só fecha quando toda a matriz de distribuição terminou.
        applied = await distribution_state.close_if_done(
            session, project_id=project_id, production_id=production_id, now=now
        )
        # Mesma transação do resultado: ou o vídeo fica gravado com o job da playlist, ou nenhum.
        await _enqueue_playlist(session, row)
        if publisher.capabilities.polls_status:
            # Import tardio: `publish_poll` importa este módulo. O acompanhamento nasce na mesma
            # transação do resultado, então nunca há envio concluído sem quem o acompanhe.
            from autochannel.pipeline.publish_poll import enqueue_poll

            await enqueue_poll(session, row, now=now)
        await session.commit()
        if applied is not None and ctx.event_bus is not None:
            production_service.publish_updated(ctx.event_bus, project_id, applied)
    _announce(ctx, publication_id, project_id, final_status)
    return {"cached": False, "external_id": result.external_id, "url": result.url}


async def _enqueue_playlist(session: AsyncSession, publication: Publication) -> None:
    """Se a série da produção é `auto_playlist`, enfileira `publish.playlist` (F3-T08).

    Roda na MESMA sessão que grava o resultado do upload: quem chama faz o commit. Só o vídeo
    longo do YouTube entra na playlist da série (Short e outras redes não). A chave de
    idempotência (série, vídeo) torna a chamada segura em retentativas.
    """
    video_id = publication.external_id
    if not video_id or publication.platform != PLATFORM or publication.format != "long":
        return
    series_id = await session.scalar(
        select(Production.series_id).where(
            Production.id == publication.production_id,
            Production.project_id == publication.project_id,
        )
    )
    if series_id is None:
        return
    series = await session.scalar(
        select(Series).where(Series.id == series_id, Series.project_id == publication.project_id)
    )
    if series is None or not series.auto_playlist:
        return
    await enqueue(
        session,
        PLAYLIST_JOB,
        {
            "series_id": str(series_id),
            "publication_id": str(publication.id),
            "video_id": video_id,
        },
        now=utcnow(),
        project_id=publication.project_id,
        rate_key=RATE_KEY,
        idempotency_key=f"{PLAYLIST_JOB}:{series_id}:{video_id}",
    )


def _playlist_http_client() -> httpx.AsyncClient:
    """Cliente HTTP do job de playlist. Testes trocam esta função por um `MockTransport`."""
    return httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=30.0))


def _playlist_auth(ctx: JobContext, account_id: uuid.UUID, token: str) -> UploadAuth:
    async def renew() -> str:
        async with ctx.session_factory() as session:
            account = await session.get(SocialAccount, account_id)
            if account is None:
                raise PermanentError("publish.stale", "conta sumiu")
            fresh = await _access_token(session, ctx, account)
            await session.commit()
            return fresh

    return UploadAuth(token=token, renew=renew)


_SERIES_LOCKS: dict[uuid.UUID, asyncio.Lock] = {}


def _series_lock(series_id: uuid.UUID) -> asyncio.Lock:
    """Um lock por série: o app é um processo só, então serializa a criação da playlist."""
    return _SERIES_LOCKS.setdefault(series_id, asyncio.Lock())


async def _reserve_or_defer(
    ctx: JobContext, series_id: uuid.UUID, project_id: uuid.UUID, operation: str, marker: str
) -> None:
    """Reserva a cota da operação uma única vez (`marker` em `playlist_refs`); sem cota, adia.

    O marcador evita gastar 50 unidades de novo a cada retentativa do mesmo job.
    """
    async with ctx.session_factory() as session:
        series = await session.scalar(
            select(Series).where(Series.id == series_id, Series.project_id == project_id)
        )
        if series is None:
            raise PermanentError("series.not_found", "série não existe")
        refs: dict[str, Any] = dict(series.playlist_refs or {})
        reserved: list[str] = list(refs.get("reserved") or [])
        if marker in reserved:
            return
        decision = await quota.reserve(
            session,
            quota.YOUTUBE,
            operation,
            now=utcnow(),
            project_id=project_id,
            job_id=ctx.job_id,
        )
        if decision.allowed:
            refs["reserved"] = [*reserved, marker]
            series.playlist_refs = refs
            await session.commit()
            return
        await session.commit()
    if decision.next_available_at is None:
        raise PermanentError("quota.invalid_decision", "cota negada sem horário")
    raise DeferredError("quota.exhausted", decision.next_available_at, "cota diária esgotada")


@job_handler(PLAYLIST_JOB)
async def publish_playlist(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    """Adiciona o vídeo à playlist da série (F3-T08). Idempotente por (série, vídeo).

    A playlist (`playlists.insert`) e o item (`playlistItems.insert`) custam 50 unidades cada.
    O id da playlist e os itens já criados ficam em `series.playlist_refs`. Vídeos da mesma
    série correm um de cada vez, relendo `playlist_refs` sob o lock: sem playlist duplicada.
    """
    series_id = uuid.UUID(str(payload["series_id"]))
    async with _series_lock(series_id):
        return await _publish_playlist_locked(ctx, payload, series_id)


async def _publish_playlist_locked(
    ctx: JobContext, payload: dict[str, Any], series_id: uuid.UUID
) -> dict[str, Any]:
    publication_id = uuid.UUID(str(payload["publication_id"]))
    video_id = str(payload["video_id"])
    async with ctx.session_factory() as session:
        statement = select(Series).where(Series.id == series_id)
        if ctx.project_id is not None:
            statement = statement.where(Series.project_id == ctx.project_id)
        series = await session.scalar(statement)
        if series is None:
            raise PermanentError("series.not_found", "série não existe")
        if not series.auto_playlist:
            return {"skipped": "auto_playlist_off"}
        refs: dict[str, Any] = dict(series.playlist_refs or {})
        items: dict[str, Any] = dict(refs.get("youtube_items") or {})
        if video_id in items:
            return {"cached": True, "item_id": items[video_id]}
        publication = await session.scalar(
            select(Publication).where(
                Publication.id == publication_id, Publication.project_id == series.project_id
            )
        )
        if publication is None or publication.external_id != video_id:
            raise PermanentError("publish.stale", "publicação ou vídeo não confere")
        account = await session.scalar(
            select(SocialAccount).where(
                SocialAccount.id == publication.social_account_id,
                SocialAccount.project_id == series.project_id,
            )
        )
        if account is None:
            raise PermanentError("publish.stale", "conta sumiu")
        token = await _access_token(session, ctx, account)
        account_id, project_id, title = account.id, series.project_id, series.name
        await session.commit()

    if refs.get("youtube") is None:
        await _reserve_or_defer(ctx, series_id, project_id, "playlists.insert", "playlist")
    await _reserve_or_defer(ctx, series_id, project_id, "playlistItems.insert", f"item:{video_id}")
    auth = _playlist_auth(ctx, account_id, token)
    async with _playlist_http_client() as client:
        playlist_id, created = await ensure_playlist(
            client, auth, title=title, known_id=refs.get("youtube")
        )
        if created:
            # Grava o id antes de adicionar o vídeo: uma falha depois não cria outra playlist.
            async with ctx.session_factory() as session:
                row = await session.get(Series, series_id)
                if row is not None:
                    saved = dict(row.playlist_refs or {})
                    saved["youtube"] = playlist_id
                    row.playlist_refs = saved
                    row.updated_at = utcnow()
                    await session.commit()
        item_id = await add_video(client, auth, playlist_id=playlist_id, video_id=video_id)

    async with ctx.session_factory() as session:
        row = await session.get(Series, series_id)
        if row is None:
            raise PermanentError("series.not_found", "série sumiu")
        saved = dict(row.playlist_refs or {})
        saved["youtube"] = playlist_id
        saved["youtube_items"] = {**dict(saved.get("youtube_items") or {}), video_id: item_id}
        row.playlist_refs = saved
        row.updated_at = utcnow()
        await session.commit()
    return {"playlist_id": playlist_id, "item_id": item_id, "created": created}


def _as_utc(value: datetime) -> datetime:
    """SQLite devolve datas sem fuso; o banco guarda sempre UTC."""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


async def _defer_for_quota(
    ctx: JobContext,
    publication_id: uuid.UUID,
    project_id: uuid.UUID,
    next_at: datetime,
    *,
    platform: str = PLATFORM,
) -> NoReturn:
    """Cota esgotada: adia o job até `next_at` ou falha se o `publishAt` ficou para trás."""
    async with ctx.session_factory() as session:
        row = await session.get(Publication, publication_id)
        project = await session.get(Project, project_id)
        zone = ZoneInfo(project.timezone if project is not None else "UTC")
        if row is not None and row.scheduled_at is not None and _as_utc(row.scheduled_at) < next_at:
            row.status = "failed"
            row.last_error = "agendamento perdido: a cota só volta depois do horário marcado"
            row.updated_at = utcnow()
            await session.commit()
            raise PermanentError("publish.schedule_lost", row.last_error)
        message = (
            "cota diária esgotada; reagendado para "
            f"{next_at.astimezone(zone).strftime('%d/%m %H:%M')} (horário local)"
        )
        if row is not None:
            row.status = "queued"
            row.last_error = message
            row.updated_at = utcnow()
        await session.commit()
    if ctx.event_bus is not None:
        ctx.event_bus.publish(
            "quota.exhausted",
            {
                "publication_id": str(publication_id),
                "platform": platform,
                "run_after": next_at.isoformat(),
            },
            project_id=project_id,
        )
    _announce(ctx, publication_id, project_id, "queued")
    raise DeferredError("quota.exhausted", next_at, "cota diária esgotada")


async def _mark(ctx: JobContext, publication_id: uuid.UUID, *, status: str, error: str) -> None:
    project_id: uuid.UUID | None = None
    async with ctx.session_factory() as session:
        row = await session.get(Publication, publication_id)
        if row is not None:
            project_id = row.project_id
            row.status = status
            row.last_error = sanitize_error_message(error)
            if status == "failed" and row.upload_state:
                kept = {k: v for k, v in row.upload_state.items() if k != QUOTA_RESERVED_KEY}
                row.upload_state = kept or None
            row.updated_at = utcnow()
            await session.commit()
    if project_id is not None:
        _announce(ctx, publication_id, project_id, status)


def _announce(
    ctx: JobContext, publication_id: uuid.UUID, project_id: uuid.UUID, status: str
) -> None:
    """Avisa a tela Publicações (SSE) de uma mudança de status. Sem barramento, não faz nada."""
    if ctx.event_bus is not None:
        ctx.event_bus.publish(
            "publication.updated",
            {"publication_id": str(publication_id), "status": status},
            project_id=project_id,
        )


async def _video_info(path: Path, platform: str) -> VideoInfo | None:
    """Tamanho, duração e proporção do arquivo para validar antes do envio (redes sem YouTube)."""
    if platform == PLATFORM:
        return None
    try:
        size = (await asyncio.to_thread(path.stat)).st_size
    except OSError:
        return None
    duration, width, height = await probe_media(path)
    if duration is None or width is None or height is None:
        return None
    return VideoInfo(size_bytes=size, duration_s=duration, width=width, height=height)
