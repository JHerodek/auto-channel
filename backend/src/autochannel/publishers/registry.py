"""Registro de publicadores por plataforma (F5-T01).

O mapa guarda **fábricas** e não importa módulos de rede no import: o adaptador só é carregado
quando a plataforma é pedida. Plataforma sem adaptador ativo levanta `publisher.not_available`.
"""

from collections.abc import Callable, Mapping

from autochannel.domain.errors import DomainError
from autochannel.publishers.base import Publisher

PublisherFactory = Callable[[], Publisher]


def _youtube() -> Publisher:
    from autochannel.publishers.youtube.publisher import YouTubePublisher

    return YouTubePublisher()


def _tiktok() -> Publisher:
    from autochannel.publishers.tiktok.publisher import TikTokPublisher

    return TikTokPublisher()


def _facebook() -> Publisher:
    from autochannel.publishers.facebook.publisher import FacebookPublisher

    return FacebookPublisher()


def _fake() -> Publisher:
    from autochannel.publishers.fake import FakePublisher

    return FakePublisher()


DEFAULT_FACTORIES: dict[str, PublisherFactory] = {
    "youtube": _youtube,
    "tiktok": _tiktok,
    "facebook": _facebook,
    "fake": _fake,
}


class PublisherRegistry:
    def __init__(self, factories: Mapping[str, PublisherFactory] | None = None) -> None:
        self._factories = dict(DEFAULT_FACTORIES if factories is None else factories)

    def platforms(self) -> list[str]:
        return sorted(self._factories)

    def get(self, platform: str) -> Publisher:
        factory = self._factories.get(platform)
        if factory is None:
            raise DomainError(
                code="publisher.not_available",
                title="Publicador indisponível",
                status=409,
                detail=f"a plataforma {platform} não tem adaptador ativo",
            )
        return factory()


_registry = PublisherRegistry()


def default_registry() -> PublisherRegistry:
    return _registry
