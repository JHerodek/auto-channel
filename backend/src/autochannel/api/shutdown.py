"""Desligamento pedido pela UI (F0-T26). Só marca o servidor; o lifespan para o worker com graça."""

from typing import Any


class ShutdownController:
    def __init__(self) -> None:
        self._server: Any = None
        self.requests = 0

    def bind(self, server: Any) -> None:
        """Liga o controlador ao `uvicorn.Server` que está rodando."""
        self._server = server

    def request_shutdown(self) -> None:
        self.requests += 1
        if self._server is not None:
            self._server.should_exit = True
