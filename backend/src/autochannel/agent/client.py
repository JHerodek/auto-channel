"""Cliente HTTP do agente de render (F6-T01b, passo 5).

`complete` e `fail` são assinados com HMAC sobre os bytes exatos enviados (`sign`), e o servidor
confere o mesmo corpo cru. `lease` e `heartbeat` usam só o token do agente.
"""

import json
import time
from typing import Any

import httpx

from autochannel.agent.signing import SIGNATURE_HEADER, TIMESTAMP_HEADER, sign

# No modo agente do desktop (F6-T05) é este mesmo cliente, com o token e a chave do agente criado
# na tela Agentes (nunca o token da instância nem segredo de nuvem).


class AgentHttpError(Exception):
    """Resposta de erro do servidor (4xx ou 5xx) para uma chamada do agente."""

    def __init__(self, status: int, code: str) -> None:
        super().__init__(f"HTTP {status}: {code}")
        self.status = status
        self.code = code


def _raise_for(response: httpx.Response) -> None:
    if response.is_success:
        return
    code = "http_error"
    try:
        body = response.json()
        if isinstance(body, dict) and isinstance(body.get("code"), str):
            code = body["code"]
    except ValueError:
        pass
    raise AgentHttpError(response.status_code, code)


class AgentClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        signing_key: bytes,
        http: httpx.AsyncClient,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._auth = {"Authorization": f"Bearer {token}"}
        self._key = signing_key
        self.http = http

    def _url(self, path: str) -> str:
        return f"{self._base}/api/v1/agents{path}"

    async def lease(
        self,
        *,
        capabilities: list[str],
        slots_free: int,
        version: str | None = None,
        os_name: str | None = None,
        gpu: str | None = None,
    ) -> dict[str, Any] | None:
        """Pede trabalho. Devolve o lease, ou None quando não há trabalho (204)."""
        response = await self.http.post(
            self._url("/lease"),
            json={
                "capabilities": capabilities,
                "slots_free": slots_free,
                "version": version,
                "os": os_name,
                "gpu": gpu,
            },
            headers=self._auth,
        )
        if response.status_code == 204:
            return None
        _raise_for(response)
        data: dict[str, Any] = response.json()
        return data

    async def heartbeat(self, job_id: str, *, progress: float) -> bool:
        """Mantém o lease. Devolve True quando o servidor pede o cancelamento do job."""
        response = await self.http.post(
            self._url(f"/jobs/{job_id}/heartbeat"),
            json={"progress": progress},
            headers=self._auth,
        )
        _raise_for(response)
        return bool(response.json()["cancel"])

    async def complete(self, job_id: str, body: dict[str, Any]) -> None:
        await self._signed_post(f"/jobs/{job_id}/complete", job_id, body)

    async def fail(self, job_id: str, *, code: str, message: str, retryable: bool) -> None:
        await self._signed_post(
            f"/jobs/{job_id}/fail",
            job_id,
            {"code": code, "message": message[:500], "retryable": retryable},
        )

    async def _signed_post(self, path: str, job_id: str, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        ts = int(time.time())
        headers = {
            **self._auth,
            "Content-Type": "application/json",
            TIMESTAMP_HEADER: str(ts),
            SIGNATURE_HEADER: sign(self._key, ts=ts, job_id=job_id, body=raw),
        }
        response = await self.http.post(self._url(path), content=raw, headers=headers)
        _raise_for(response)
