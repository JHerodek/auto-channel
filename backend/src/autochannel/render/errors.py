"""Erros do render. São retryáveis: falha de processo ou timeout costuma passar."""

from autochannel.jobs.errors import RetryableError


class RenderError(RetryableError):
    def __init__(self, message: str, code: str = "render.failed") -> None:
        super().__init__(code, message)
