"""Erros de publicação compartilhados pelas plataformas (F1-T24a; a cota vem na F1-T24b)."""

from autochannel.jobs.errors import PermanentError, RetryableError


class QuotaExceededError(RetryableError):
    """Cota diária da plataforma esgotada. A F1-T24b decide o reagendamento."""

    def __init__(self, platform: str, message: str = "cota diária esgotada") -> None:
        super().__init__(f"{platform}.quota_exceeded", message)
        self.platform = platform


class AuthRejectedError(PermanentError):
    """A plataforma recusou a credencial mesmo depois de renovar o token."""

    def __init__(self, platform: str, message: str = "credencial recusada") -> None:
        super().__init__(f"{platform}.auth_rejected", message)
        self.platform = platform
