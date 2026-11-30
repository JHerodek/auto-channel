"""Nome do cookie de sessão por perfil: no painel online usa o prefixo __Host- (F6-T05)."""

from types import SimpleNamespace
from typing import cast

from fastapi import Request

from autochannel.api.auth.guard import SESSION_COOKIE, SESSION_COOKIE_HYBRID, session_cookie_name


def _request(profile: str) -> Request:
    fake = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(deploy_profile=profile)))
    return cast(Request, fake)


def test_hybrid_uses_host_prefix_so_no_subdomain_can_overwrite_it() -> None:
    assert session_cookie_name(_request("hybrid")) == SESSION_COOKIE_HYBRID == "__Host-ac_session"


def test_other_profiles_keep_the_plain_name() -> None:
    assert session_cookie_name(_request("desktop")) == SESSION_COOKIE == "ac_session"
    assert session_cookie_name(_request("dev")) == "ac_session"
