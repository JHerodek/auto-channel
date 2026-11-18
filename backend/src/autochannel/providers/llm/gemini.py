"""Adaptador do Google Gemini (SDK `google-genai`), com saída estruturada validada por Pydantic."""

import re
from collections.abc import Callable
from typing import Any

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, ValidationError

from autochannel.providers.llm.errors import (
    InvalidModelOutputError,
    ProviderAuthError,
    ProviderUnavailableError,
    RateLimitedError,
)
from autochannel.providers.llm.port import LLMResult

MAX_ATTEMPTS = 2  # 1 tentativa + 1 nova com o erro de validação anexado (ficha F1-T01)
_RETRY_DELAY = re.compile(r"^\s*(\d+(?:\.\d+)?)s\s*$")

ClientFactory = Callable[[str], Any]


def _retry_after(error: genai_errors.APIError) -> float | None:
    """Lê `retryDelay` (ex.: "12s") dos detalhes do erro 429, se houver."""
    body = getattr(error, "details", None) or {}
    stack: list[Any] = [body]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            value = node.get("retryDelay")
            if isinstance(value, str):
                match = _RETRY_DELAY.match(value)
                if match:
                    return float(match.group(1))
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return None


def _map_api_error(error: genai_errors.APIError) -> Exception:
    code = getattr(error, "code", None)
    if code == 429:
        return RateLimitedError(retry_after_s=_retry_after(error))
    if code in (401, 403):
        return ProviderAuthError(str(code))
    if isinstance(code, int) and code >= 500:
        return ProviderUnavailableError(str(code))
    return error


class GeminiProvider:
    name = "gemini"

    def __init__(
        self, api_key: str, model: str, client_factory: ClientFactory | None = None
    ) -> None:
        self.model = model
        factory = client_factory or (lambda key: genai.Client(api_key=key))
        self._client = factory(api_key)

    async def generate_structured[T: BaseModel](
        self, *, system: str, user: str, schema: type[T], temperature: float = 0.7
    ) -> LLMResult[T]:
        config = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_schema=schema,
            temperature=temperature,
        )
        prompt = user
        tokens_in = tokens_out = 0
        for attempt in range(MAX_ATTEMPTS):
            try:
                response = await self._client.aio.models.generate_content(
                    model=self.model, contents=prompt, config=config
                )
            except genai_errors.APIError as error:
                mapped = _map_api_error(error)
                if mapped is error:
                    raise
                raise mapped from error
            except (httpx.TransportError, TimeoutError) as error:
                # Timeout e falha de rede não chegam como APIError: também são transitórios.
                raise ProviderUnavailableError(str(error) or type(error).__name__) from error

            usage = response.usage_metadata
            tokens_in += (usage.prompt_token_count or 0) if usage else 0
            tokens_out += (usage.candidates_token_count or 0) if usage else 0
            try:
                parsed = schema.model_validate_json(response.text or "")
            except (ValidationError, ValueError) as error:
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
        raise InvalidModelOutputError(
            "sem resposta válida"
        )  # pragma: no cover - loop sempre retorna ou levanta
