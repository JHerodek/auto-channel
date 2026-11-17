"""Erros que o worker pode levantar ao executar um job. A classe decide se há retry."""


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
