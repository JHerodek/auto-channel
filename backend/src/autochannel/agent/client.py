"""Cliente HTTP do Render Agent (F6-T01b).

Assina `complete` e `fail` com HMAC. Nunca registra o token nem a chave em log.
"""

import asyncio
import base64
import json
import time
from pathlib import Path
from typing import Any

import httpx

from autochannel.agent.signing import SIGNATURE_HEADER, TIMESTAMP_HEADER, sign

LEASE_PATH = "/api/v1/agents/lease"


class AgentClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        signing_key: bytes,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._token = token
        self._key = signing_key
        self._http = http or httpx.AsyncClient(timeout=30.0)

    @classmethod
    def from_b64_key(
        cls, base_url: str, token: str, signing_key_b64: str, **kwargs: Any
    ) -> "AgentClient":
        return cls(base_url, token, base64.b64decode(signing_key_b64), **kwargs)

    def _auth(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"}

    async def lease(self, body: dict[str, Any]) -> httpx.Response:
        return await self._http.post(f"{self._base}{LEASE_PATH}", json=body, headers=self._auth())

    async def heartbeat(self, job_id: str, progress: float, message: str | None = None) -> bool:
        """Devolve `True` quando o servidor cancelou o job."""
        response = await self._http.post(
            f"{self._base}/api/v1/agents/jobs/{job_id}/heartbeat",
            json={"progress": progress, "message": message},
            headers=self._auth(),
        )
        response.raise_for_status()
        return bool(response.json().get("cancel", False))

    async def _signed_post(self, path: str, job_id: str, body: dict[str, Any]) -> httpx.Response:
        raw = json.dumps(body, separators=(",", ":")).encode()
        ts = int(time.time())
        headers = {
            **self._auth(),
            "Content-Type": "application/json",
            TIMESTAMP_HEADER: str(ts),
            SIGNATURE_HEADER: sign(self._key, ts=ts, job_id=job_id, body=raw),
        }
        return await self._http.post(f"{self._base}{path}", content=raw, headers=headers)

    async def complete(self, job_id: str, body: dict[str, Any]) -> httpx.Response:
        return await self._signed_post(f"/api/v1/agents/jobs/{job_id}/complete", job_id, body)

    async def fail(
        self, job_id: str, code: str, message: str, *, retryable: bool
    ) -> httpx.Response:
        body = {"code": code, "message": message[:500], "retryable": retryable}
        return await self._signed_post(f"/api/v1/agents/jobs/{job_id}/fail", job_id, body)

    async def put_output(self, url: str, path: Path) -> None:
        data = await asyncio.to_thread(path.read_bytes)
        response = await self._http.put(url, content=data, headers={"Content-Type": "video/mp4"})
        response.raise_for_status()

    async def get_input(self, url: str, dest: Path) -> None:
        response = await self._http.get(url)
        response.raise_for_status()
        await asyncio.to_thread(dest.write_bytes, response.content)

    async def aclose(self) -> None:
        await self._http.aclose()
