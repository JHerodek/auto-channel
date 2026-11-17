"""Aplicação FastAPI da instalação local (processo único, ADR-011)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.routing import APIRoute
from sqlalchemy.ext.asyncio import AsyncEngine

from autochannel import __version__
from autochannel.api.errors import register_error_handlers
from autochannel.api.security import (
    LocalSecurityMiddleware,
    SecuritySettings,
    build_security_settings,
)
from autochannel.api.v1.router import api_v1
from autochannel.config import get_settings
from autochannel.db.engine import create_engine
from autochannel.db.session import create_session_factory
from autochannel.logging import configure_logging
from autochannel.secrets.kek import KekProvider, kek_from_env


def _operation_id(route: APIRoute) -> str:
    """IDs estáveis `<tag>_<nome>` para gerar o cliente TS (ver api-conventions)."""
    tag = route.tags[0] if route.tags else "api"
    return f"{tag}_{route.name}"


def create_app(
    security: SecuritySettings | None = None,
    engine: AsyncEngine | None = None,
    kek_provider: KekProvider | None = None,
) -> FastAPI:
    settings = get_settings()
    cfg = security or build_security_settings(
        port=settings.port,
        extra_hosts=settings.extra_hosts,
        dev_origins=settings.dev_origins,
    )
    db_engine = engine or create_engine(settings.database_url)
    kek = kek_provider or kek_from_env(settings.app_master_key.get_secret_value())

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        configure_logging(settings.deploy_profile)
        if settings.deploy_profile == "dev":
            # Só no perfil dev o token aparece no log, e uma vez por início (ADR-012).
            structlog.get_logger().info("instance_token", token=cfg.token)
        yield
        await db_engine.dispose()

    app = FastAPI(
        title="Auto-Channel",
        version=__version__,
        generate_unique_id_function=_operation_id,
        lifespan=lifespan,
    )
    app.state.security = cfg
    app.state.engine = db_engine
    app.state.kek = kek
    app.state.session_factory = create_session_factory(db_engine)

    @app.get("/healthz", tags=["sistema"])
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    register_error_handlers(app)
    app.include_router(api_v1)
    app.add_middleware(LocalSecurityMiddleware, cfg=cfg)

    return app


app = create_app()
