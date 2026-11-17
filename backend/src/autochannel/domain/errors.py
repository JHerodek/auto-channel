class DomainError(Exception):
    """Erro de regra de negócio. A camada `api/` converte em Problem Details (RFC 9457)."""

    def __init__(
        self,
        code: str,
        title: str,
        status: int = 400,
        detail: str | None = None,
        errors: list[dict[str, str]] | None = None,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(title)
        self.code = code
        self.title = title
        self.status = status
        self.detail = detail
        self.errors = errors or []
        self.retry_after = retry_after  # segundos, vai no cabeçalho Retry-After
