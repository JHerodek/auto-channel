from typing import Any

import pytest

from autochannel.config import Settings
from autochannel.domain.errors import DomainError
from autochannel.storage.registry import get_transfer_store
from autochannel.storage.s3 import S3Storage


def _settings(**env: str) -> Settings:
    values: dict[str, Any] = dict(env)
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


def test_hybrid_with_bucket_returns_s3_storage() -> None:
    store = get_transfer_store(_settings(DEPLOY_PROFILE="hybrid", S3_BUCKET="bucket-x"))
    assert isinstance(store, S3Storage)


def test_hybrid_without_bucket_is_a_clear_error() -> None:
    with pytest.raises(DomainError) as error:
        get_transfer_store(_settings(DEPLOY_PROFILE="hybrid"))
    assert error.value.code == "storage.s3_not_configured"


def test_desktop_has_no_transfer_store() -> None:
    assert get_transfer_store(_settings(DEPLOY_PROFILE="desktop")) is None


def test_storage_backend_s3_is_refused() -> None:
    with pytest.raises(DomainError) as error:
        get_transfer_store(_settings(STORAGE_BACKEND="s3", DEPLOY_PROFILE="hybrid", S3_BUCKET="b"))
    assert error.value.code == "storage.backend_unsupported"
