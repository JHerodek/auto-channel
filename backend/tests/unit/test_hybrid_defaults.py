"""Ordem padrão de render por perfil (F6-T05, passo 6): hybrid e desktop."""

from pathlib import Path

import pytest
from fastapi import FastAPI

from autochannel.api.main import create_app
from autochannel.api.security import build_security_settings
from autochannel.config import Settings
from autochannel.db.engine import create_engine
from autochannel.render.backends.routing import default_render_backends
from autochannel.secrets.kek import StaticKekProvider
from tests.conftest import hybrid_security, migrated_db_url

CALLBACK_SECRET = "segredo-de-teste-" + "0" * 32  # inventado


@pytest.fixture(autouse=True)
def _no_render_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("RENDER_BACKENDS", "LAMBDA_FUNCTION_NAME", "LAMBDA_CALLBACK_URL"):
        monkeypatch.delenv(name, raising=False)


def test_hybrid_default_puts_the_agent_first_and_lambda_when_configured() -> None:
    assert default_render_backends("hybrid", lambda_ready=True) == "agent,lambda,inline"


def test_hybrid_default_drops_lambda_until_it_is_configured() -> None:
    assert default_render_backends("hybrid", lambda_ready=False) == "agent,inline"


@pytest.mark.parametrize("profile", ["desktop", "dev"])
def test_other_profiles_default_to_inline_only(profile: str) -> None:
    assert default_render_backends(profile, lambda_ready=True) == "inline"


def _app(tmp_path: Path, profile: str, **overrides: str) -> FastAPI:
    url = migrated_db_url(tmp_path, f"{profile}.db")
    values: dict[str, object] = {
        "deploy_profile": profile,
        "database_url": url,
        "S3_BUCKET": "autochannel-test",
        "STORAGE_ROOT": (tmp_path / "storage").as_posix(),
        **overrides,
    }
    settings = Settings.model_validate(values)
    security = (
        hybrid_security()
        if profile == "hybrid"
        else build_security_settings(8000, deploy_profile=profile)
    )
    return create_app(
        security,
        kek_provider=StaticKekProvider(b"k" * 32),
        engine=create_engine(url),
        run_worker=False,
        settings=settings,
    )


def test_effective_hybrid_order_with_lambda_configured(tmp_path: Path) -> None:
    app = _app(
        tmp_path,
        "hybrid",
        LAMBDA_FUNCTION_NAME="auto-channel-render",
        LAMBDA_CALLBACK_URL="https://painel.teste.local/api/v1/render/callback",
        LAMBDA_CALLBACK_SECRET=CALLBACK_SECRET,
    )
    assert app.state.render_order == ["agent", "lambda", "inline"]


def test_hybrid_starts_without_lambda_configuration(tmp_path: Path) -> None:
    app = _app(tmp_path, "hybrid")
    assert app.state.render_order == ["agent", "inline"]


def test_desktop_keeps_inline_only(tmp_path: Path) -> None:
    app = _app(tmp_path, "desktop")
    assert app.state.render_order == ["inline"]
