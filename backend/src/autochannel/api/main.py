"""Aplicação FastAPI da instalação local (processo único, ADR-011)."""

import asyncio
import hashlib
import hmac
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import structlog
from fastapi import FastAPI, Query
from fastapi.routing import APIRoute
from sqlalchemy.ext.asyncio import AsyncEngine

from autochannel import __version__
from autochannel.api.errors import register_error_handlers
from autochannel.api.events import EventBus
from autochannel.api.security import (
    LocalSecurityMiddleware,
    SecuritySettings,
    build_security_settings,
)
from autochannel.api.shutdown import ShutdownController
from autochannel.api.static import mount_spa
from autochannel.api.v1.router import api_v1
from autochannel.config import Settings, effective_render_backends, get_settings
from autochannel.db.engine import create_engine
from autochannel.db.session import create_session_factory
from autochannel.jobs.worker import Worker
from autochannel.logging import configure_logging
from autochannel.providers.llm.prompts.loader import seed_prompts
from autochannel.providers.registry import load_ai_limits
from autochannel.scheduler.runner import build_scheduler
from autochannel.secrets.kek import KekProvider, kek_from_env
from autochannel.secrets.service import verify_kek
from autochannel.storage.registry import get_transfer_store


def _log_worker_exit(task: "asyncio.Task[None]") -> None:
    """O worker só deve terminar na parada; qualquer outro fim precisa aparecer no log."""
    if not task.cancelled() and task.exception() is not None:
        structlog.get_logger().error("worker_stopped_unexpectedly", exc_info=task.exception())


def _operation_id(route: APIRoute) -> str:
    """IDs estáveis `<tag>_<nome>` para gerar o cliente TS (ver api-conventions)."""
    tag = route.tags[0] if route.tags else "api"
    return f"{tag}_{route.name}"


def create_app(
    security: SecuritySettings | None = None,
    engine: AsyncEngine | None = None,
    kek_provider: KekProvider | None = None,
    run_worker: bool | None = None,
    settings: Settings | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    cfg = security or build_security_settings(
        port=settings.port,
        extra_hosts=settings.extra_hosts,
        dev_origins=settings.dev_origins,
        deploy_profile=settings.deploy_profile,
    )
    db_engine = engine or create_engine(settings.database_url)
    kek = kek_provider or kek_from_env(settings.app_master_key.get_secret_value())

    start_worker = settings.run_worker if run_worker is None else run_worker
    session_factory = create_session_factory(db_engine)

    @asynccontextmanager
    async def lifespan(app_: FastAPI) -> AsyncIterator[None]:
        configure_logging(settings.deploy_profile)
        async with session_factory() as seed_session:
            # Seeds globais de prompts: idempotente (F1-T03).
            await seed_prompts(seed_session)
            await seed_session.commit()
            # Limites rpm/rpd de IA das Configurações (o limitador começa vazio) (F1-T01).
            await load_ai_limits(seed_session)
            # KEK trocada (ex.: reinstalação em outro PC): marca credenciais, sem apagar (F2-T14).
            await verify_kek(seed_session, kek)
            await seed_session.commit()
        if settings.deploy_profile == "dev":
            # Só no perfil dev o token aparece no log, e uma vez por início (ADR-012).
            structlog.get_logger().info("instance_token", token=cfg.token)
        lambda_stop = asyncio.Event()
        lambda_task: asyncio.Task[None] | None = None
        if (
            start_worker
            and settings.deploy_profile == "hybrid"
            and "lambda" in effective_render_backends(settings)
            and settings.lambda_function_name
        ):
            import boto3

            from autochannel.render.backends.lambda_backend import LambdaSettings
            from autochannel.render.backends.lambda_loop import run_lambda_dispatcher

            lambda_task = asyncio.create_task(
                run_lambda_dispatcher(
                    session_factory,
                    client=boto3.client("lambda"),
                    transfer=app_.state.transfer_store,
                    storage_root=Path(settings.storage_root),
                    settings=LambdaSettings(
                        function_name=settings.lambda_function_name,
                        callback_url=settings.lambda_callback_url,
                    ),
                    stop=lambda_stop,
                )
            )
        worker: Worker | None = None
        worker_task: asyncio.Task[None] | None = None
        scheduler = None
        if start_worker:
            if settings.deploy_profile == "dev":
                import autochannel.jobs.handlers_dev
            # Handlers de pipeline da F1: registrados ao subir o worker.
            import autochannel.pipeline.ai_image
            import autochannel.pipeline.analytics
            import autochannel.pipeline.assets
            import autochannel.pipeline.audio_master
            import autochannel.pipeline.engagement
            import autochannel.pipeline.export
            import autochannel.pipeline.guardrails
            import autochannel.pipeline.hardware
            import autochannel.pipeline.ideation
            import autochannel.pipeline.insights
            import autochannel.pipeline.publish
            import autochannel.pipeline.render_assemble
            import autochannel.pipeline.render_segments
            import autochannel.pipeline.scene_swap
            import autochannel.pipeline.script
            import autochannel.pipeline.seo
            import autochannel.pipeline.storyboard
            import autochannel.pipeline.strategy.keywords
            import autochannel.pipeline.thumbnails
            import autochannel.pipeline.timeline
            import autochannel.pipeline.video_gen
            import autochannel.pipeline.voice  # noqa: F401

            worker = Worker(
                session_factory,
                worker_id="inline:main",
                event_bus=app_.state.event_bus,
                kek=kek,
                allow_fake=settings.deploy_profile == "dev",
                storage_root=Path(settings.storage_root),
                exclude_segments_when_agents_online=settings.deploy_profile == "hybrid",
            )
            app_.state.worker = worker
            worker_task = asyncio.create_task(worker.run())
            worker_task.add_done_callback(_log_worker_exit)
            scheduler = build_scheduler(session_factory)
            scheduler.start()
        try:
            yield
        finally:
            if scheduler is not None:
                scheduler.shutdown(wait=False)
            lambda_stop.set()
            if lambda_task is not None:
                await lambda_task
            if worker is not None and worker_task is not None:
                await worker.stop(grace_seconds=30)
                await worker_task
            await db_engine.dispose()

    # Documentação interativa e schema só no perfil dev: fora dele, a API não expõe seu mapa.
    docs_url = "/docs" if settings.deploy_profile == "dev" else None
    app = FastAPI(
        title="Auto-Channel",
        version=__version__,
        generate_unique_id_function=_operation_id,
        lifespan=lifespan,
        docs_url=docs_url,
        redoc_url=None,
        openapi_url="/openapi.json" if docs_url else None,
    )
    app.state.security = cfg
    app.state.engine = db_engine
    app.state.kek = kek
    app.state.session_factory = session_factory
    app.state.deploy_profile = settings.deploy_profile
    app.state.event_bus = EventBus()
    app.state.storage_root = Path(settings.storage_root)
    # Área de troca de agentes e Lambda (só hybrid; erro claro no startup se faltar S3_BUCKET).
    app.state.transfer_store = get_transfer_store(settings)
    app.state.lambda_callback_secret = settings.lambda_callback_secret
    app.state.render_backends = settings.render_backends
    app.state.setup_token = settings.setup_token
    # O redirect do OAuth é o loopback na porta efetiva (o Google exige correspondência exata).
    app.state.oauth_base_url = f"http://127.0.0.1:{settings.port}"
    app.state.oauth_transport = None  # testes injetam um Google simulado
    app.state.token_revoker = None  # None = revogador real do Google; testes injetam um fake
    app.state.shutdown = ShutdownController()

    @app.get("/healthz", tags=["sistema"])
    async def healthz(
        challenge: Annotated[str | None, Query(max_length=128)] = None,
    ) -> dict[str, str]:
        """Saúde da instância. Com `?challenge=<texto>`, devolve também `proof`.

        `proof` é o HMAC-SHA256 do desafio com o token da instância. O Electron confere antes de
        entregar o cookie: um processo que ocupou a porta no lugar do backend não conhece o token
        e não consegue provar nada. O token em si nunca sai por aqui.
        """
        body = {"status": "ok", "version": __version__}
        if challenge is not None:
            mac = hmac.new(cfg.token.encode(), challenge.encode(), hashlib.sha256)
            body["proof"] = mac.hexdigest()
        return body

    register_error_handlers(app)
    app.include_router(api_v1)
    if settings.static_dir:
        mount_spa(app, Path(settings.static_dir))  # por último: o fallback só vê o que sobrou
    app.add_middleware(LocalSecurityMiddleware, cfg=cfg)

    return app


app = create_app()
