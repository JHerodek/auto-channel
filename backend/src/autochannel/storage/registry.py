"""Escolha da área de troca pela configuração (F6-T02). Única função com `if` de perfil/backend."""

from autochannel.config import Settings
from autochannel.domain.errors import DomainError
from autochannel.storage.s3 import S3Storage
from autochannel.storage.transfer import TransferStore

SUPPORTED_STORAGE_BACKENDS = frozenset({"local"})  # storage principal; S3 nunca é principal


def validate_storage_settings(settings: Settings) -> None:
    """Erros claros no startup: `s3` como storage principal não existe (ARQUITETURA §2.4)."""
    if settings.storage_backend not in SUPPORTED_STORAGE_BACKENDS:
        raise DomainError(
            code="storage.backend_unsupported",
            title="Armazenamento não suportado",
            status=500,
            detail=(
                f"STORAGE_BACKEND={settings.storage_backend!r} não é suportado. "
                "O storage principal é sempre local; S3 só existe como área de troca (S3_BUCKET)."
            ),
        )
    if settings.deploy_profile == "hybrid" and not settings.s3_bucket:
        raise DomainError(
            code="storage.s3_not_configured",
            title="Bucket S3 não configurado",
            status=500,
            detail="No perfil hybrid defina S3_BUCKET (área de troca e backup).",
        )


def get_transfer_store(settings: Settings) -> TransferStore | None:
    """`S3Storage` no `hybrid`; `None` nos outros perfis (sem área de troca)."""
    validate_storage_settings(settings)
    if settings.deploy_profile != "hybrid":
        return None
    return S3Storage(settings.s3_bucket)
