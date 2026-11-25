"""Erros de provedor de LLM, traduzidos para o worker (RetryableError / PermanentError)."""


class LLMError(Exception):
    """Base dos erros de provedor de LLM."""


class RateLimitedError(LLMError):
    """O provedor respondeu 429. `retry_after_s` vem do cabeçalho/detalhe, se houver."""

    def __init__(self, retry_after_s: float | None = None) -> None:
        super().__init__(f"rate limited (retry_after_s={retry_after_s})")
        self.retry_after_s = retry_after_s


class ProviderUnavailableError(LLMError):
    """Erro 5xx ou timeout do provedor. Transitório."""


class ProviderAuthError(LLMError):
    """401/403: chave inválida ou sem permissão. Permanente."""


class InvalidModelOutputError(LLMError):
    """A saída não validou o schema, mesmo após a nova tentativa."""


class ProviderRequestError(LLMError):
    """4xx que não é auth nem limite (pedido inválido, recurso inexistente). Não adianta repetir."""
