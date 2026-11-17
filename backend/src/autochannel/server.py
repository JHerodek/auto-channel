"""Servidor local: escuta só em 127.0.0.1 (ADR-012)."""

import os

import uvicorn

from autochannel.api.main import create_app
from autochannel.api.security import build_security_settings
from autochannel.config import get_settings
from autochannel.db.migrate import upgrade_to_head

LOCAL_HOST = "127.0.0.1"
CONTAINER_ENV = "AUTOCHANNEL_IN_CONTAINER"


def serve(host: str = LOCAL_HOST, port: int = 8000, reload: bool = False) -> None:
    """Inicia a API. Fora do container de dev, recusa qualquer endereço que não seja 127.0.0.1.

    Com `reload=True` (desenvolvimento), o uvicorn recarrega o código; o app é criado pelo
    caminho de importação, então a porta vai por `AUTOCHANNEL_PORT` (herdada pelo processo filho).
    """
    in_container = os.environ.get(CONTAINER_ENV) == "1"
    # 0.0.0.0 só dentro do container de dev (porta publicada apenas no host, ADR-012).
    allowed = {LOCAL_HOST, "0.0.0.0"} if in_container else {LOCAL_HOST}  # noqa: S104
    if host not in allowed:
        raise SystemExit(
            f"Recusado: o Auto-Channel só escuta em {LOCAL_HOST} (ADR-012). "
            f"Endereço pedido: {host}. Só o container de desenvolvimento pode usar outro "
            f"endereço, com {CONTAINER_ENV}=1."
        )
    upgrade_to_head()  # banco novo nasce com o schema; banco existente só avança
    if reload:
        os.environ["AUTOCHANNEL_PORT"] = str(port)
        uvicorn.run("autochannel.api.main:app", host=host, port=port, reload=True)
        return
    settings = get_settings()
    cfg = build_security_settings(
        port=port,
        extra_hosts=settings.extra_hosts,
        dev_origins=settings.dev_origins,
    )
    app = create_app(cfg)
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=port))
    app.state.shutdown.bind(server)  # o botão "Sair do Auto-Channel" usa este servidor
    server.run()
