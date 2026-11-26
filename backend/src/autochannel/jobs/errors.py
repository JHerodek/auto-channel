"""Erros que o worker pode levantar ao executar um job. A classe decide se há retry."""

import re
from datetime import datetime


class RetryableError(Exception):
    """Falha transitória (rede, provedor indisponível): o job volta a `queued` com atraso."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


class PermanentError(Exception):
    """Falha definitiva (validação, orçamento estourado): o job vai para `failed`, sem retry."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


class DeferredError(Exception):
    """Adiar o job até `run_after` sem gastar tentativa (ex.: cota diária esgotada)."""

    def __init__(self, code: str, run_after: datetime, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code
        self.run_after = run_after


_SECRET_PARAM = re.compile(
    r"(?i)\b(api_?key|key|token|access_token|secret|password|auth)=([^&\s\"']+)"
)
_AUTH_SCHEME = re.compile(r"(?i)\b(Bearer|OAuth)\s+[A-Za-z0-9._~+/=-]+")  # Meta usa OAuth no upload
MAX_ERROR_MESSAGE = 500


def sanitize_error_message(message: str, limit: int = MAX_ERROR_MESSAGE) -> str:
    """Mensagem de exceção segura para guardar e exibir: sem segredos em URL/cabeçalho e curta.

    Exceções de bibliotecas HTTP costumam repetir a URL pedida (com `?key=...`); o detalhe cru
    fica só no log estruturado, nunca em `jobs.error`, que a API devolve.
    """
    cleaned = _SECRET_PARAM.sub(r"\1=***", message)
    cleaned = _AUTH_SCHEME.sub(r"\1 ***", cleaned)
    if len(cleaned) > limit:
        cleaned = cleaned[: limit - 1] + "…"
    return cleaned
