"""Servidor do E2E para o Playwright (F1-T29, passo 4): o app real, perfil dev e provedores fake.

Sobe em 127.0.0.1:8000 com o worker ligado. Grava o token da instância em `<dados>/token.txt`
para o navegador de teste autenticar (cookie `ac_token`). Não é usado pelo pytest.
"""

import json
import os
import socket
import tempfile
from pathlib import Path
from typing import Any

import httpx
import uvicorn

from autochannel.api.main import create_app
from autochannel.api.security import build_security_settings
from autochannel.config import get_settings
from autochannel.db.engine import create_engine
from autochannel.secrets.kek import StaticKekProvider
from tests.conftest import migrated_db_url
from tests.e2e.fakes import ScriptedLLM

PORT = 8000
VITE_ORIGIN = "127.0.0.1:5173"
UPLOAD_SESSION = "https://upload.example/e2e-session"
STUB_ACCESS_TOKEN = "test-key-0000"  # noqa: S105 (valor inventado; o fake nunca o valida)
CHANNEL_ID = "UC-e2e"


def block_external_network() -> None:
    """Falha qualquer conexão que não seja loopback: o E2E nunca fala com a rede real."""
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex

    def check(sock: socket.socket, address: Any) -> None:
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            host = str(address[0])
            if host not in ("127.0.0.1", "::1", "localhost"):
                raise OSError(f"E2E: conexão externa bloqueada: {host}")

    def connect(sock: socket.socket, address: Any) -> None:
        check(sock, address)
        original_connect(sock, address)

    def connect_ex(sock: socket.socket, address: Any) -> int:
        check(sock, address)
        return original_connect_ex(sock, address)

    patched: dict[str, Any] = {"connect": connect, "connect_ex": connect_ex}
    for name, function in patched.items():
        setattr(socket.socket, name, function)


def install_fake_youtube(data: Path, app: Any) -> None:
    """Google e YouTube simulados (ADR-013): OAuth, `videos.insert`, `PUT` e `thumbnails.set`.

    Cada chamada é gravada em `<dados>/youtube-calls.jsonl` para o spec conferir o que "saiu".
    """
    import autochannel.pipeline.publish as publish_module
    from autochannel.publishers.base import (
        PublicationInput,
        RemoteStatus,
        UploadContext,
        UploadResult,
    )
    from autochannel.publishers.youtube.publisher import YouTubePublisher

    log = data / "youtube-calls.jsonl"

    def record(entry: dict[str, Any]) -> None:
        with log.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")

    def google(request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com":
            record({"call": "oauth.token"})
            return httpx.Response(
                200,
                json={"access_token": "at-e2e", "refresh_token": "rt-e2e", "scope": "x"},
            )
        if request.url.host == "www.googleapis.com" and request.url.path.endswith("/channels"):
            record({"call": "channels.list"})
            return httpx.Response(
                200, json={"items": [{"id": CHANNEL_ID, "snippet": {"title": "Canal E2E"}}]}
            )
        raise AssertionError(f"chamada inesperada ao Google: {request.method} {request.url}")

    def youtube(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if request.method == "POST" and "upload/youtube/v3/videos" in url:
            body = json.loads(request.content)
            record({"call": "videos.insert", "status": body.get("status", {})})
            return httpx.Response(200, headers={"Location": UPLOAD_SESSION})
        if request.method == "PUT" and url == UPLOAD_SESSION:
            record({"call": "videos.upload"})
            return httpx.Response(200, json={"id": "vid-e2e-1"})
        if request.method == "POST" and "thumbnails/set" in url:
            record({"call": "thumbnails.set"})
            return httpx.Response(200, json={})
        raise AssertionError(f"chamada inesperada à API do YouTube: {request.method} {url}")

    app.state.oauth_transport = httpx.MockTransport(google)
    app.state.token_revoker = _NoRevoke()
    transport = httpx.MockTransport(youtube)

    class Publisher:
        platform = "youtube"
        capabilities = YouTubePublisher.capabilities

        async def validate(self, pub: PublicationInput) -> list[str]:
            return await YouTubePublisher().validate(pub)

        async def status(self, external_id: str, ctx: UploadContext) -> RemoteStatus:
            return RemoteStatus(state="done")

        async def upload(self, pub: PublicationInput, ctx: UploadContext) -> UploadResult:
            ctx.transport = transport
            return await YouTubePublisher().upload(pub, ctx)

    async def token(_session: Any, _ctx: Any, _account: Any) -> str:
        return STUB_ACCESS_TOKEN

    vars(publish_module)["publisher_for"] = lambda platform: Publisher()
    vars(publish_module)["_access_token"] = token


class _NoRevoke:
    async def revoke(self, token: str) -> bool:
        return True


def main() -> None:
    data = Path(os.environ.get("E2E_DATA_DIR") or tempfile.mkdtemp(prefix="ac-e2e-"))
    data.mkdir(parents=True, exist_ok=True)
    os.environ.update(
        {
            "DEPLOY_PROFILE": "dev",
            "STORAGE_ROOT": str(data / "storage"),
            "AUTOCHANNEL_RUN_WORKER": "1",
        }
    )
    get_settings.cache_clear()
    block_external_network()

    import autochannel.pipeline.script as script_module
    import autochannel.providers.registry as registry_module

    llm = ScriptedLLM()
    # O registro instancia o fake pelo nome do módulo: troca por um LLM com respostas roteirizadas.
    vars(registry_module)["FakeLLMProvider"] = lambda model: llm
    vars(script_module)["DEFAULT_TARGET_S"] = 24.0

    security = build_security_settings(
        PORT,
        extra_hosts=VITE_ORIGIN,
        dev_origins=f"http://{VITE_ORIGIN}",
    )
    (data / "token.txt").write_text(security.token, encoding="utf-8")
    app = create_app(
        security,
        engine=create_engine(migrated_db_url(data, "e2e.db")),
        kek_provider=StaticKekProvider(b"k" * 32),
        run_worker=True,
    )
    install_fake_youtube(data, app)
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
