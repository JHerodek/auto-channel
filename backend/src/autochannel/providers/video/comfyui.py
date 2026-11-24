"""Adaptador ComfyUI local (F3-T24): submete um workflow no formato API, consulta e baixa o vídeo.

Rotas (ComfyUI): `POST /prompt` (`{"prompt": wf, "client_id"}` → `prompt_id`), `GET /history/{id}`
(saídas quando conclui), `GET /view?filename=&subfolder=&type=output`, `POST /interrupt`,
`POST /queue {"delete": [id]}`. Confirmar rotas e formato do workflow na documentação atual do
ComfyUI antes de usar com um servidor real (Etapa final). Testes usam `httpx.MockTransport`.

Segurança: a URL só aceita localhost, 127.0.0.1 ou IP privado (salvo `allow_remote`); nunca segue
redirecionamento para fora do host; download limitado a 500 MB.
"""

import asyncio
import ipaddress
import json
import uuid
from copy import deepcopy
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from autochannel.domain.errors import DomainError
from autochannel.providers.llm.errors import ProviderUnavailableError
from autochannel.providers.video.port import VideoGenHandle, VideoGenRequest, VideoGenStatus

NAME = "comfyui"
MAX_DOWNLOAD_BYTES = 500 * 1024 * 1024
WORKFLOW_DIR = Path(__file__).parent / "workflows"
MARKER_PREFIX = "{{"
MARKER_SUFFIX = "}}"


def frames_for(duration_s: float, fps: int = 24) -> int:
    """Quadros para a duração pedida, no formato 4n+1 que o Wan 2.2 aceita (F3-T24, passo 2)."""
    raw = max(1, round(duration_s * fps))
    steps = max(1, round((raw - 1) / 4))
    return 4 * steps + 1


def check_url(url: str, *, allow_remote: bool = False) -> str:
    """Aceita só o próprio computador ou rede privada. Sem `allow_remote`, o resto é recusado."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise DomainError(code="comfy.url_not_allowed", title="URL do ComfyUI inválida", status=422)
    host = parsed.hostname
    if host == "localhost":
        return url
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if allow_remote:
            return url
        raise DomainError(
            code="comfy.url_not_allowed",
            title="Só o computador local ou a rede privada são aceitos",
            status=422,
        ) from None
    # rede de metadados (169.254.x.x) é link-local: fica de fora mesmo parecendo privada
    if address.is_loopback or (address.is_private and not address.is_link_local):
        return url
    if allow_remote:
        return url
    raise DomainError(
        code="comfy.url_not_allowed",
        title="Só o computador local ou a rede privada são aceitos",
        status=422,
    )


def load_workflow(name: str) -> dict[str, Any]:
    """`wan22_5b_t2v@v1` → arquivo versionado. Workflows não são editados: ganham `@v2`."""
    path = WORKFLOW_DIR / f"{name}.json"
    if not path.exists():
        raise DomainError(code="comfy.unknown_workflow", title="Workflow desconhecido", status=422)
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def render_workflow(workflow: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    """Troca os marcadores `{{nome}}` pelos valores. Marcador sem valor é erro."""
    rendered = deepcopy(workflow)
    _substitute(rendered, params)
    return rendered


def _substitute(node: Any, params: dict[str, Any]) -> Any:
    if isinstance(node, dict):
        for key, value in list(node.items()):
            node[key] = _substitute(value, params)
        return node
    if isinstance(node, list):
        return [_substitute(item, params) for item in node]
    if isinstance(node, str) and node.startswith(MARKER_PREFIX) and node.endswith(MARKER_SUFFIX):
        name = node[len(MARKER_PREFIX) : -len(MARKER_SUFFIX)].strip()
        if name not in params or params[name] is None:
            raise DomainError(
                code="comfy.missing_param",
                title="Parâmetro do workflow sem valor",
                status=422,
                errors=[{"field": name, "message": "informe o valor"}],
            )
        return params[name]
    return node


class ComfyUIProvider:
    name = NAME

    def __init__(
        self,
        base_url: str,
        workflow: str,
        *,
        allow_remote: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = check_url(base_url, allow_remote=allow_remote).rstrip("/")
        self.workflow_name = workflow
        self.transport = transport
        self.client_id = uuid.uuid4().hex

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.base_url, timeout=30.0, transport=self.transport, follow_redirects=False
        )

    def estimate_cost_usd(self, req: VideoGenRequest) -> float:
        return 0.0  # local e gratuito; usa a GPU do computador

    async def submit(self, req: VideoGenRequest) -> VideoGenHandle:
        workflow = render_workflow(
            load_workflow(self.workflow_name),
            {
                "prompt": req.prompt,
                "width": req.width,
                "height": req.height,
                "frames": max(1, round(req.duration_s * 24)),
                "seed": req.seed if req.seed is not None else 0,
            },
        )
        async with self._client() as client:
            response = await self._request(
                client, "POST", "/prompt", json={"prompt": workflow, "client_id": self.client_id}
            )
        return VideoGenHandle(provider=NAME, operation_id=str(response.json()["prompt_id"]))

    async def poll(self, handle: VideoGenHandle) -> VideoGenStatus:
        async with self._client() as client:
            response = await self._request(client, "GET", f"/history/{handle.operation_id}")
        history = response.json().get(handle.operation_id)
        if not history:
            return VideoGenStatus(state="running")
        status = history.get("status", {})
        if status.get("status_str") == "error":
            return VideoGenStatus(state="failed", error="o ComfyUI reportou erro no workflow")
        if _output_files(history):
            return VideoGenStatus(state="succeeded", progress=1.0)
        return VideoGenStatus(state="running")

    async def download(self, handle: VideoGenHandle, dest: Path) -> Path:
        async with self._client() as client:
            response = await self._request(client, "GET", f"/history/{handle.operation_id}")
            files = _output_files(response.json()[handle.operation_id])
            if not files:
                raise ProviderUnavailableError("o ComfyUI não devolveu arquivo")
            first = files[0]
            async with client.stream(
                "GET",
                "/view",
                params={
                    "filename": first["filename"],
                    "subfolder": first.get("subfolder", ""),
                    "type": first.get("type", "output"),
                },
            ) as view:
                if view.status_code != 200:
                    raise ProviderUnavailableError(f"download recusado: {view.status_code}")
                dest.parent.mkdir(parents=True, exist_ok=True)
                written = 0
                with dest.open("wb") as handle_file:
                    async for chunk in view.aiter_bytes():
                        written += len(chunk)
                        if written > MAX_DOWNLOAD_BYTES:
                            await asyncio.to_thread(dest.unlink, True)
                            raise DomainError(
                                code="comfy.download_too_large",
                                title="Arquivo grande demais",
                                status=422,
                            )
                        handle_file.write(chunk)
        return dest

    async def cancel(self, handle: VideoGenHandle) -> None:
        async with self._client() as client:
            await self._request(client, "POST", "/interrupt")
            await self._request(client, "POST", "/queue", json={"delete": [handle.operation_id]})

    async def _request(
        self, client: httpx.AsyncClient, method: str, path: str, **kwargs: Any
    ) -> httpx.Response:
        try:
            response = await client.request(method, path, **kwargs)
        except httpx.TransportError as error:
            raise ProviderUnavailableError("ComfyUI não respondeu; ele está aberto?") from error
        if response.status_code >= 500:
            raise ProviderUnavailableError(str(response.status_code))
        response.raise_for_status()
        return response


def _output_files(history: dict[str, Any]) -> list[dict[str, Any]]:
    files: list[dict[str, Any]] = []
    for node in (history.get("outputs") or {}).values():
        for key in ("videos", "gifs", "images"):
            for item in node.get(key, []) or []:
                if isinstance(item, dict) and item.get("filename"):
                    files.append(item)
    return files


RECOMMENDED_VRAM_MB = 8 * 1024  # abaixo disso o aviso aparece; não bloqueia (F3-T26, passo 1)


async def check_connection(
    base_url: str,
    workflow: str,
    *,
    allow_remote: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Relatório do ComfyUI: alcance, GPU e VRAM (`GET /system_stats`) e o workflow escolhido.

    Não lança erro de rede: devolve `reachable=false` com a dica para o usuário.
    Aviso de VRAM baixa não impede salvar a configuração.
    """
    url = check_url(base_url, allow_remote=allow_remote).rstrip("/")
    workflow_ok = True
    try:
        load_workflow(workflow)
    except DomainError:
        workflow_ok = False
    report: dict[str, Any] = {
        "reachable": False,
        "version": None,
        "devices": [],
        "workflow_ok": workflow_ok,
        "warnings": [],
        "hint": None,
    }
    try:
        async with httpx.AsyncClient(
            base_url=url, timeout=10.0, transport=transport, follow_redirects=False
        ) as client:
            response = await client.get("/system_stats")
    except httpx.HTTPError:
        report["hint"] = "Abra o ComfyUI e confira a URL."
        return report
    if response.status_code != 200:
        report["hint"] = f"O ComfyUI respondeu {response.status_code}. Confira a URL e a versão."
        return report
    data = response.json()
    devices: list[dict[str, Any]] = [
        {
            "name": str(device.get("name", "")),
            "vram_total_mb": int(device.get("vram_total", 0)) // (1024 * 1024),
            "vram_free_mb": int(device.get("vram_free", 0)) // (1024 * 1024),
        }
        for device in data.get("devices", [])
        if isinstance(device, dict)
    ]
    report["reachable"] = True
    report["version"] = str((data.get("system") or {}).get("comfyui_version", "")) or None
    report["devices"] = devices
    largest_vram = max((int(device["vram_total_mb"]) for device in devices), default=0)
    if devices and largest_vram < RECOMMENDED_VRAM_MB:
        report["warnings"].append("low_vram")
    if not workflow_ok:
        report["hint"] = f"O workflow {workflow} não existe nesta instalação."
    return report
