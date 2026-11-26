import pytest

from autochannel.config import Settings
from autochannel.domain.errors import DomainError
from autochannel.storage.registry import get_transfer_store
from autochannel.storage.s3 import S3Storage


def _settings(**kwargs: object) -> Settings:
    return Settings(_env_file=None, **kwargs)  # type: ignore[arg-type]


def test_hybrid_without_bucket_fails_at_startup() -> None:
    with pytest.raises(DomainError) as info:
        get_transfer_store(_settings(deploy_profile="hybrid", s3_bucket=""))
    assert info.value.code == "storage.s3_not_configured"


def test_storage_backend_s3_is_refused_with_clear_error() -> None:
    with pytest.raises(DomainError) as info:
        get_transfer_store(_settings(deploy_profile="desktop", storage_backend="s3"))
    assert info.value.code == "storage.backend_unsupported"


def test_desktop_has_no_transfer_store() -> None:
    assert get_transfer_store(_settings(deploy_profile="desktop")) is None


def test_hybrid_with_bucket_returns_s3_storage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    store = get_transfer_store(_settings(deploy_profile="hybrid", s3_bucket="bucket-x"))
    assert isinstance(store, S3Storage)
