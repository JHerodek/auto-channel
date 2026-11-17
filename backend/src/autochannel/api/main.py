"""Aplicação FastAPI da instalação local (processo único, ADR-011)."""

from fastapi import FastAPI
from fastapi.routing import APIRoute

from autochannel import __version__
from autochannel.api.errors import register_error_handlers
from autochannel.api.v1.router import api_v1


def _operation_id(route: APIRoute) -> str:
    """IDs estáveis `<tag>_<nome>` para gerar o cliente TS (ver api-conventions)."""
    tag = route.tags[0] if route.tags else "api"
    return f"{tag}_{route.name}"


def create_app() -> FastAPI:
    app = FastAPI(
        title="Auto-Channel",
        version=__version__,
        generate_unique_id_function=_operation_id,
    )

    @app.get("/healthz", tags=["sistema"])
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    register_error_handlers(app)
    app.include_router(api_v1)

    return app


app = create_app()
