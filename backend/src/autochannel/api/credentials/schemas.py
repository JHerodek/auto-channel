"""Esquemas de entrada de credenciais. O `secret` é `SecretStr`: não aparece em repr nem em logs."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, SecretStr

SecretInput = Annotated[SecretStr, Field(min_length=1, max_length=4096)]


class CredentialCreate(BaseModel):
    provider: str = Field(min_length=1, max_length=32)
    kind: Literal["api_key", "oauth_token", "oauth_client"]
    label: str = Field(min_length=1, max_length=120)
    secret: SecretInput
    scopes: list[str] = Field(default_factory=list, max_length=50)


class CredentialReplace(BaseModel):
    secret: SecretInput
