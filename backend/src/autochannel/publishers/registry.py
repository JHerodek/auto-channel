"""Registro de publicadores por plataforma (F5-T01).

O mapa guarda **fábricas** e não importa módulos de rede no import: o adaptador só é carregado
quando a plataforma é pedida. Plataforma sem adaptador ativo levanta `publisher.not_available`.
"""

import uuid
from collections.abc import Callable, Mapping
from typing import Any

from autochannel.domain.errors import DomainError
from autochannel.jobs.ratelimit import LIMITS, Limits
from autochannel.publishers.base import Capabilities, Publisher

# Limite de início de envio por conta (token bucket + um envio por vez). Valores conservadores:
# os números oficiais ainda não foram conferidos. TODO(F5-T26): confirmar na documentação.
LIMITS.setdefault("tiktok", Limits(rpm=6, concurrency=1))
LIMITS.setdefault("instagram", Limits(rpm=10, concurrency=1))
LIMITS.setdefault("facebook", Limits(rpm=10, concurrency=1))
# Consultas de status do acompanhamento: bucket próprio, para não disputar com os envios.
LIMITS.setdefault("tiktok-status", Limits(rpm=20))
LIMITS.setdefault("facebook-status", Limits(rpm=20))


def upload_rate_key(platform: str, account_id: uuid.UUID) -> str:
    """`rate_key` do envio: o prefixo escolhe o limite da rede, o sufixo isola a conta."""
    return f"{platform}:{account_id}"


def poll_rate_key(platform: str, account_id: uuid.UUID) -> str:
    """`rate_key` das consultas de status (bucket separado do envio)."""
    return f"{platform}-status:{account_id}"


PublisherFactory = Callable[[], Publisher]
# Publicador que depende de dados da conta (ex.: Instagram: tipo de login e id do perfil).
AccountPublisherFactory = Callable[[str, Mapping[str, Any]], Publisher]


def _youtube() -> Publisher:
    from autochannel.publishers.youtube.publisher import YouTubePublisher

    return YouTubePublisher()


def _tiktok() -> Publisher:
    from autochannel.publishers.tiktok.publisher import TikTokPublisher

    return TikTokPublisher()


def _facebook() -> Publisher:
    from autochannel.publishers.facebook.publisher import FacebookPublisher

    return FacebookPublisher()


def _instagram_for_account(external_account_id: str, extra: Mapping[str, Any]) -> Publisher:
    from autochannel.publishers.instagram.publisher import InstagramPublisher

    # O tipo de login vem da conta (decidido no spike F5-T05); sem ele o adaptador recusa.
    return InstagramPublisher(
        login_type=str(extra.get("login_type", "")), ig_user_id=external_account_id
    )


def _instagram_capabilities() -> Capabilities:
    from autochannel.publishers.instagram.publisher import InstagramPublisher

    return InstagramPublisher.capabilities


def _fake() -> Publisher:
    from autochannel.publishers.fake import FakePublisher

    return FakePublisher()


DEFAULT_FACTORIES: dict[str, PublisherFactory] = {
    "youtube": _youtube,
    "tiktok": _tiktok,
    "facebook": _facebook,
    "fake": _fake,
}


DEFAULT_ACCOUNT_FACTORIES: dict[str, AccountPublisherFactory] = {
    "instagram": _instagram_for_account,
}
ACCOUNT_CAPABILITIES: dict[str, Callable[[], Capabilities]] = {
    "instagram": _instagram_capabilities,
}


class PublisherRegistry:
    def __init__(
        self,
        factories: Mapping[str, PublisherFactory] | None = None,
        account_factories: Mapping[str, AccountPublisherFactory] | None = None,
    ) -> None:
        self._factories = dict(DEFAULT_FACTORIES if factories is None else factories)
        # Com `factories` customizado (testes), não há fábrica por conta, salvo se pedida.
        self._account_factories = dict(
            (DEFAULT_ACCOUNT_FACTORIES if factories is None else {})
            if account_factories is None
            else account_factories
        )

    def platforms(self) -> list[str]:
        return sorted({*self._factories, *self._account_factories})

    def account_bound_platforms(self) -> frozenset[str]:
        return frozenset(self._account_factories)

    def capabilities(self, platform: str) -> Capabilities:
        """Capacidades da plataforma, sem precisar de uma conta (a matriz as consulta antes)."""
        loader = ACCOUNT_CAPABILITIES.get(platform)
        if platform in self._account_factories and loader is not None:
            return loader()
        return self.get(platform).capabilities

    def get_for_account(
        self, platform: str, *, external_account_id: str, extra: Mapping[str, Any]
    ) -> Publisher:
        """Publicador já ligado à conta; as plataformas sem dados de conta usam `get`."""
        account_factory = self._account_factories.get(platform)
        if account_factory is not None:
            return account_factory(external_account_id, extra)
        return self.get(platform)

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
