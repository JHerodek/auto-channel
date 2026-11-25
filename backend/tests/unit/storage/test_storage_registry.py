import pytest

from autochannel.config import Settings
from autochannel.domain.errors import DomainError
from autochannel.storage.registry import get_transfer_store
from autochannel.storage.s3 import S3Storage


def _settings(
    *, deploy_profile: str, s3_bucket: str | None = None, storage_backend: str = "local"
) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        deploy_profile=deploy_profile,
        s3_bucket=s3_bucket,
        storage_backend=storage_backend,
    )


def test_hybrid_with_bucket_returns_s3_storage() -> None:
    store = get_transfer_store(_settings(deploy_profile="hybrid", s3_bucket="bucket-x"))
    assert isinstance(store, S3Storage)


def test_hybrid_without_bucket_is_a_clear_error() -> None:
    with pytest.raises(DomainError) as error:
        get_transfer_store(_settings(deploy_profile="hybrid"))
    assert error.value.code == "storage.s3_not_configured"


def test_desktop_has_no_transfer_store() -> None:
    assert get_transfer_store(_settings(deploy_profile="desktop")) is None


def test_storage_backend_s3_is_refused() -> None:
    with pytest.raises(DomainError) as error:
        get_transfer_store(_settings(deploy_profile="hybrid", s3_bucket="b", storage_backend="s3"))
    assert error.value.code == "storage.backend_unsupported"
