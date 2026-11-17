"""Aplicação FastAPI da instalação local (processo único, ADR-011)."""

from fastapi import FastAPI

from autochannel import __version__


def create_app() -> FastAPI:
    app = FastAPI(title="Auto-Channel", version=__version__)

    @app.get("/healthz", tags=["sistema"])
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    return app


app = create_app()
