"""Servidor do E2E para o Playwright (F1-T29, passo 4): o app real, perfil dev e provedores fake.

Sobe em 127.0.0.1:8000 com o worker ligado. Grava o token da instância em `<dados>/token.txt`
para o navegador de teste autenticar (cookie `ac_token`). Não é usado pelo pytest.
"""

import os
import tempfile
from pathlib import Path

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
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
