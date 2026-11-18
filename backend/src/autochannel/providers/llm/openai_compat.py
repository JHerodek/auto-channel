"""Adaptador compatível com OpenAI: `POST {base_url}/chat/completions` com saída `json_schema`."""

import json
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from autochannel.providers.llm.errors import (
    InvalidModelOutputError,
    LLMError,
    ProviderAuthError,
    ProviderUnavailableError,
    RateLimitedError,
)
from autochannel.providers.llm.port import LLMResult

MAX_ATTEMPTS = 2

# Degraus de `response_format`, do mais estrito ao mais tolerante. Um provedor que recusa o
# schema (HTTP 400/422, comum em serviços que aceitam só um subconjunto do JSON Schema) faz o
# adaptador descer um degrau; o degrau que funcionou é lembrado nas próximas chamadas.
MODE_STRICT = "json_schema_strict"
MODE_SCHEMA = "json_schema"
MODE_OBJECT = "json_object"
_MODES = (MODE_STRICT, MODE_SCHEMA, MODE_OBJECT)
_SCHEMA_REJECTED = (400, 422)


def strict_json_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Cópia do schema no formato que os provedores "estritos" pedem.

    Todo objeto ganha `additionalProperties: false` e todos os campos em `required`.
    """

    def visit(node: Any) -> Any:
        if isinstance(node, list):
            return [visit(item) for item in node]
        if not isinstance(node, dict):
            return node
        out = {key: visit(value) for key, value in node.items()}
        properties = out.get("properties")
        if isinstance(properties, dict):
            out["additionalProperties"] = False
            out["required"] = list(properties)
        return out

    result = visit(schema)
    return result if isinstance(result, dict) else schema


def _response_format(mode: str, schema: dict[str, Any]) -> dict[str, Any]:
    if mode == MODE_STRICT:
        return {
            "type": "json_schema",
            "json_schema": {"name": "out", "schema": strict_json_schema(schema), "strict": True},
        }
    if mode == MODE_SCHEMA:
        return {"type": "json_schema", "json_schema": {"name": "out", "schema": schema}}
    return {"type": "json_object"}


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("Retry-After", "").strip()
    try:
        return float(value)
    except ValueError:
        return None


class OpenAICompatProvider:
    name = "openai_compat"

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        *,
        name: str = "openai_compat",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """`api_key` vazio = acesso anônimo (sem cabeçalho Authorization)."""
        self.model = model
        self.name = name
        self._mode_index = 0  # degrau de `_MODES` que o provedor aceita
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}"} if api_key else {},
            timeout=60.0,
            transport=transport,
        )

    @staticmethod
    def _system_for(mode: str, system: str, json_schema: dict[str, Any]) -> str:
        if mode != MODE_OBJECT:
            return system
        # `json_object` garante JSON válido, mas não o formato: o schema vai no prompt.
        return (
            f"{system}\n\nResponda SOMENTE com um objeto JSON que siga este JSON Schema, "
            f"sem texto fora do JSON:\n{json.dumps(json_schema, ensure_ascii=False)}"
        )

    async def generate_structured[T: BaseModel](
        self, *, system: str, user: str, schema: type[T], temperature: float = 0.7
    ) -> LLMResult[T]:
        json_schema = schema.model_json_schema()
        prompt = user
        tokens_in = tokens_out = 0
        invalid_outputs = 0
        while True:
            mode = _MODES[self._mode_index]
            body = {
                "model": self.model,
                "temperature": temperature,
                "messages": [
                    {"role": "system", "content": self._system_for(mode, system, json_schema)},
                    {"role": "user", "content": prompt},
                ],
                "response_format": _response_format(mode, json_schema),
            }
            try:
                response = await self._client.post("/chat/completions", json=body)
            except httpx.TransportError as error:
                raise ProviderUnavailableError(str(error)) from error

            status = response.status_code
            if status in _SCHEMA_REJECTED and self._mode_index + 1 < len(_MODES):
                self._mode_index += 1  # o provedor recusou este formato: tenta o próximo
                continue
            if status == 429:
                raise RateLimitedError(_retry_after(response))
            if status in (401, 403):
                raise ProviderAuthError(str(status))
            if status >= 500:
                raise ProviderUnavailableError(str(status))
            if status >= 400:
                raise LLMError(f"HTTP {status}")

            data = response.json()
            usage = data.get("usage") or {}
            tokens_in += int(usage.get("prompt_tokens") or 0)
            tokens_out += int(usage.get("completion_tokens") or 0)
            content = data["choices"][0]["message"]["content"] or ""
            try:
                parsed = schema.model_validate_json(content)
            except ValidationError as error:
                invalid_outputs += 1
                if invalid_outputs >= MAX_ATTEMPTS:
                    raise InvalidModelOutputError(str(error)) from error
                prompt = (
                    f"{user}\n\nSua resposta anterior era inválida: {error}. "
                    "Responda só o JSON válido."
                )
                continue
            return LLMResult(
                parsed=parsed, model=self.model, tokens_in=tokens_in, tokens_out=tokens_out
            )

    async def aclose(self) -> None:
        await self._client.aclose()
