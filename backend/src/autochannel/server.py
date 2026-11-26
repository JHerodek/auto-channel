"""Servidor local: escuta só em 127.0.0.1 (ADR-012)."""

import logging
import os
from datetime import UTC, datetime

import uvicorn

from autochannel.api.main import create_app
from autochannel.api.security import build_security_settings, is_oauth_callback
from autochannel.config import data_paths, get_settings
from autochannel.db.migrate import upgrade_to_head
from autochannel.repair.locks import remove_pid_file, write_pid_file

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
    # O filtro vale também no modo `--reload` (dev): code e state não podem ir ao log de acesso.
    logging.getLogger("uvicorn.access").addFilter(RedactOAuthQuery())
    if reload:
        os.environ["AUTOCHANNEL_PORT"] = str(port)
        uvicorn.run("autochannel.api.main:app", host=host, port=port, reload=True)
        return
    settings = get_settings()
    cfg = build_security_settings(
        port=port,
        extra_hosts=settings.extra_hosts,
        dev_origins=settings.dev_origins,
        deploy_profile=settings.deploy_profile,
        public_host=settings.public_host,
    )
    app = create_app(cfg)
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=port))
    app.state.shutdown.bind(server)  # o botão "Sair do Auto-Channel" usa este servidor
    # PID registrado para o `--repair` saber se o servidor ainda está de pé (F2-T11).
    data_dir = data_paths(settings).db.parent
    write_pid_file(data_dir, os.getpid(), datetime.now(UTC))
    try:
        server.run()
    finally:
        remove_pid_file(data_dir)


class RedactOAuthQuery(logging.Filter):
    """Tira `code` e `state` do log de acesso do uvicorn no retorno do OAuth (vai a arquivo)."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
            target = args[2].split("?", 1)[0]
            if is_oauth_callback(target):
                record.args = (args[0], args[1], target, *args[3:])
        return True
