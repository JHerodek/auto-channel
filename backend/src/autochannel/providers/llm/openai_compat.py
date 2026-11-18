"""Adaptador compatível com OpenAI: `POST {base_url}/chat/completions` com saída `json_schema`."""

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
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}"} if api_key else {},
            timeout=60.0,
            transport=transport,
        )

    async def generate_structured[T: BaseModel](
        self, *, system: str, user: str, schema: type[T], temperature: float = 0.7
    ) -> LLMResult[T]:
        response_format: dict[str, Any] = {
            "type": "json_schema",
            "json_schema": {"name": "out", "schema": schema.model_json_schema(), "strict": True},
        }
        prompt = user
        tokens_in = tokens_out = 0
        for attempt in range(MAX_ATTEMPTS):
            body = {
                "model": self.model,
                "temperature": temperature,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
                "response_format": response_format,
            }
            try:
                response = await self._client.post("/chat/completions", json=body)
            except httpx.TransportError as error:
                raise ProviderUnavailableError(str(error)) from error

            status = response.status_code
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
                if attempt + 1 >= MAX_ATTEMPTS:
                    raise InvalidModelOutputError(str(error)) from error
                prompt = (
                    f"{user}\n\nSua resposta anterior era inválida: {error}. "
                    "Responda só o JSON válido."
                )
                continue
            return LLMResult(
                parsed=parsed, model=self.model, tokens_in=tokens_in, tokens_out=tokens_out
            )
        raise InvalidModelOutputError("sem resposta válida")  # pragma: no cover

    async def aclose(self) -> None:
        await self._client.aclose()
