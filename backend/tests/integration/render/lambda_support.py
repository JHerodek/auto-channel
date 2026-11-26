"""Apoio dos testes do Lambda (F6-T03b): app hybrid com `lambda`, cliente e S3 falsos (moto)."""

import hashlib
import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pydantic import SecretStr
from tests.conftest import (
    HYBRID_BASE_URL,
    HYBRID_SETUP_TOKEN,
    complete_hybrid_setup,
    hybrid_security,
    migrated_db_url,
)
from tests.integration.agent.support import AGENT_BUCKET, app_state

from autochannel.agent.signing import SIGNATURE_HEADER, TIMESTAMP_HEADER, sign
from autochannel.api.main import create_app
from autochannel.config import Settings
from autochannel.db.engine import create_engine
from autochannel.render.backends.lambda_backend import LambdaRenderBackend, LambdaTarget
from autochannel.secrets.kek import StaticKekProvider
from autochannel.storage.s3 import S3Storage

FAKE_CALLBACK_KEY = "test-callback-key-0000"  # chave inventada, só dos testes
LAMBDA_SECRET = FAKE_CALLBACK_KEY
LAMBDA_FUNCTION = "autochannel-render-test"
CALLBACK_URL = "https://exemplo.invalid/api/v1/render/callback"
TEST_KEK = StaticKekProvider(b"k" * 32)
SECURITY = hybrid_security()
CALLBACK_PATH = "/api/v1/render/callback"
SECRET_PARAM_REF = "/autochannel/lambda-callback-secret"  # noqa: S105 (referência SSM)


class FakeLambdaClient:
    """Grava as chamadas de `invoke` e responde o que o teste pedir (sem AWS)."""

    def __init__(self, *, status: int = 202, error: Exception | None = None) -> None:
        self.status = status
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def invoke(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return {"StatusCode": self.status}

    def event(self, index: int = -1) -> dict[str, Any]:
        """Evento que o Lambda receberia na chamada `index` (JSON já decodificado)."""
        loaded: dict[str, Any] = json.loads(self.calls[index]["Payload"])
        return loaded


@contextmanager
def lambda_client(tmp_path: Path, s3: Any) -> Iterator[TestClient]:
    """App `hybrid` com `RENDER_BACKENDS=lambda,inline`; a área de troca é o S3 falso."""
    url = migrated_db_url(tmp_path)
    settings = Settings(
        deploy_profile="hybrid",
        AUTOCHANNEL_SETUP_TOKEN=HYBRID_SETUP_TOKEN,  # type: ignore[call-arg]
        database_url=url,
        run_worker=False,
        s3_bucket=AGENT_BUCKET,
        storage_root=(tmp_path / "storage").as_posix(),
        render_backends="lambda,inline",
        lambda_function_name=LAMBDA_FUNCTION,
        lambda_callback_url=CALLBACK_URL,
        lambda_callback_secret=SecretStr(LAMBDA_SECRET),
    )
    app = create_app(
        SECURITY,
        kek_provider=TEST_KEK,
        engine=create_engine(url),
        run_worker=False,
        settings=settings,
    )
    app.state.transfer_store = S3Storage(AGENT_BUCKET, client=s3)
    client = TestClient(app, base_url=HYBRID_BASE_URL)
    client.cookies.set("ac_token", SECURITY.token)
    complete_hybrid_setup(client)
    with client:
        yield client


def make_backend(
    client: TestClient, fake: FakeLambdaClient, tmp_path: Path, s3: Any
) -> LambdaRenderBackend:
    """Despachante com o cliente falso, o S3 falso e as configurações do app de teste."""
    state = app_state(client)
    return LambdaRenderBackend(
        client=fake,
        target=LambdaTarget(
            function_name=LAMBDA_FUNCTION,
            callback_url=CALLBACK_URL,
            secret_param=SECRET_PARAM_REF,
        ),
        transfer=S3Storage(AGENT_BUCKET, client=s3),
        storage_root=tmp_path / "storage",
        session_factory=state.session_factory,
        event_bus=state.event_bus,
    )


def signed_headers(job_id: str, body: bytes, *, ts: int | None = None) -> dict[str, str]:
    """Cabeçalhos de assinatura como o Lambda manda: HMAC sobre o corpo cru."""
    stamp = int(time.time()) if ts is None else ts
    signature = sign(LAMBDA_SECRET.encode(), ts=stamp, job_id=job_id, body=body)
    return {
        "Content-Type": "application/json",
        TIMESTAMP_HEADER: str(stamp),
        SIGNATURE_HEADER: signature,
    }


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def now_utc() -> datetime:
    return datetime.now(UTC)


__all__ = [
    "CALLBACK_PATH",
    "CALLBACK_URL",
    "LAMBDA_FUNCTION",
    "LAMBDA_SECRET",
    "SECRET_PARAM_REF",
    "FakeLambdaClient",
    "lambda_client",
    "make_backend",
    "now_utc",
    "sha256_hex",
    "signed_headers",
]
