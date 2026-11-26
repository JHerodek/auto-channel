import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.ext.asyncio import AsyncEngine

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings, build_security_settings
from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.user import User

LOCAL_BASE_URL = "http://127.0.0.1:8000"
# Perfil hybrid (F6-T05): domínio fictício e valores de teste inventados (nunca reais).
HYBRID_PUBLIC_HOST = "painel.teste.local"
HYBRID_BASE_URL = f"https://{HYBRID_PUBLIC_HOST}"
HYBRID_SETUP_TOKEN = "token-de-configuracao-de-teste-0000000000"  # noqa: S105
HYBRID_PASSWORD = "senha-do-painel-0000"  # noqa: S105  (senha de teste, inventada)


def migrated_db_url(tmp_path: Path, name: str = "app.db") -> str:
    """SQLite com o schema e a linha única de `users` (a migração 0001 a insere em produção)."""
    db_file = tmp_path / name
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    with sync_engine.begin() as conn:
        conn.execute(
            sa.insert(User.__table__).values(  # type: ignore[arg-type]
                id=uuid.uuid4(),
                singleton=True,
                name="Usuário local",
                theme="system",
                locale="pt-BR",
                login_enabled=False,
                auto_lock_minutes=30,
                failed_attempts=0,
                help_seen=[],
                created_at=datetime(2026, 11, 17, 12, 0, tzinfo=UTC),
                updated_at=datetime(2026, 11, 17, 12, 0, tzinfo=UTC),
            )
        )
    sync_engine.dispose()
    return f"sqlite+aiosqlite:///{db_file}"


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 't.db'}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


@pytest.fixture
def local_security() -> SecuritySettings:
    return build_security_settings(8000)


@pytest.fixture
def local_client(local_security: SecuritySettings, tmp_path: Path) -> TestClient:
    """Cliente com Host local e o cookie do token da instância (ADR-012)."""
    app = create_app(
        local_security,
        engine=create_engine(migrated_db_url(tmp_path)),
        run_worker=False,
    )
    client = TestClient(app, base_url=LOCAL_BASE_URL)
    client.cookies.set("ac_token", local_security.token)
    return client


@pytest.fixture(autouse=True, scope="session")
def _aws_test_guard() -> Iterator[None]:
    """Testes nunca usam credenciais AWS reais (F6-T02, regra 1 da F6)."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("AWS_ACCESS_KEY_ID", "testing")
        patch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
        patch.setenv("AWS_SECURITY_TOKEN", "testing")
        patch.setenv("AWS_SESSION_TOKEN", "testing")
        patch.setenv("AWS_DEFAULT_REGION", "us-east-1")
        patch.delenv("AWS_PROFILE", raising=False)
        yield


def hybrid_security() -> SecuritySettings:
    """Segurança do perfil hybrid: Host fixo no domínio público, sem token de instância."""
    return build_security_settings(8000, deploy_profile="hybrid", public_host=HYBRID_PUBLIC_HOST)


def complete_hybrid_setup(client: TestClient) -> str:
    """Faz a configuração inicial do painel e devolve o código de recuperação."""
    response = client.post(
        "/api/v1/auth/setup",
        json={"setup_token": HYBRID_SETUP_TOKEN, "password": HYBRID_PASSWORD},
    )
    assert response.status_code == 200, response.text
    code: str = response.json()["recovery_code"]
    return code
