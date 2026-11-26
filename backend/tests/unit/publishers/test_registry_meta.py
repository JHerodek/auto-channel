"""Registro do Instagram, que depende da conta (F5-T14)."""

import pytest

from autochannel.jobs.errors import PermanentError
from autochannel.publishers.registry import PublisherRegistry, default_registry


def test_instagram_is_listed_and_has_capabilities_without_an_account() -> None:
    registry = default_registry()
    assert "instagram" in registry.platforms()
    assert registry.capabilities("instagram").native_schedule is False
    assert registry.capabilities("facebook").native_schedule is True


def test_instagram_publisher_is_built_from_the_account_data() -> None:
    publisher = default_registry().get_for_account(
        "instagram",
        external_account_id="1789",
        extra={"login_type": "business_login_for_instagram"},
    )
    assert publisher.platform == "instagram"
    assert publisher.login_type == "business_login_for_instagram"  # type: ignore[attr-defined]
    assert publisher.ig_user_id == "1789"  # type: ignore[attr-defined]


def test_instagram_without_login_type_is_refused() -> None:
    with pytest.raises(PermanentError) as info:
        default_registry().get_for_account("instagram", external_account_id="1789", extra={})
    assert info.value.code == "instagram.login_type"


def test_platforms_without_account_data_use_the_plain_factory() -> None:
    publisher = PublisherRegistry().get_for_account("facebook", external_account_id="1", extra={})
    assert publisher.platform == "facebook"


def test_upload_rate_key_picks_the_network_limit_and_isolates_the_account() -> None:
    import uuid

    from autochannel.jobs.ratelimit import get_limits
    from autochannel.publishers.registry import upload_rate_key

    account = uuid.uuid4()
    key = upload_rate_key("tiktok", account)
    assert key == f"tiktok:{account}"
    assert get_limits(key).concurrency == 1  # um envio por vez na conta
    assert get_limits(key).rpm is not None
    assert get_limits(upload_rate_key("instagram", account)).concurrency == 1
    assert get_limits(upload_rate_key("facebook", account)).concurrency == 1
