"""Erros do módulo de segredos. Mensagens nunca incluem o segredo."""


class SecretsError(Exception):
    """Falha de cifra, chave mestra ausente ou inválida. `code` é estável para a API."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
