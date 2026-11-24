"""Registro de publicadores (F5-T01): fábricas preguiçosas e 409 sem adaptador."""

import pytest

from autochannel.domain.errors import DomainError
from autochannel.publishers.fake import FakePublisher
from autochannel.publishers.registry import PublisherRegistry, default_registry


def test_get_returns_the_fake_adapter() -> None:
    publisher = PublisherRegistry().get("fake")
    assert isinstance(publisher, FakePublisher)


def test_platform_without_adapter_is_409() -> None:
    with pytest.raises(DomainError) as info:
        PublisherRegistry().get("x")
    assert info.value.code == "publisher.not_available"
    assert info.value.status == 409


def test_factories_are_lazy_and_can_be_replaced() -> None:
    calls: list[str] = []

    def factory() -> FakePublisher:
        calls.append("built")
        return FakePublisher(platform="tiktok")

    registry = PublisherRegistry({"tiktok": factory})
    assert calls == []  # nada é construído antes do pedido
    assert registry.get("tiktok").platform == "tiktok"
    assert calls == ["built"]


def test_default_registry_knows_youtube() -> None:
    assert "youtube" in default_registry().platforms()
    assert default_registry().get("youtube").platform == "youtube"
