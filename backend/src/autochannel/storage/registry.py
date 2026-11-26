"""Escolha da área de troca pela configuração (F6-T02). Nunca `if backend ==` fora daqui."""

from autochannel.config import Settings
from autochannel.domain.errors import DomainError
from autochannel.storage.s3 import S3Storage
from autochannel.storage.transfer import TransferStore


def get_transfer_store(settings: Settings) -> TransferStore | None:
    if settings.storage_backend != "local":
        raise DomainError(
            code="storage.backend_unsupported",
            title="STORAGE_BACKEND só aceita 'local'",
            status=500,
            detail="O storage principal é local; o S3 é só área de troca do hybrid.",
        )
    if settings.deploy_profile != "hybrid":
        return None  # desktop e dev não têm área de troca
    if not settings.s3_bucket:
        raise DomainError(
            code="storage.s3_not_configured",
            title="Perfil hybrid sem S3_BUCKET",
            status=500,
        )
    return S3Storage(settings.s3_bucket)
