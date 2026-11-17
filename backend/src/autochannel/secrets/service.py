"""Serviço de credenciais: cifra, decifra para jobs internos e nunca expõe o segredo."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.credential import Credential
from autochannel.domain.errors import DomainError
from autochannel.secrets.crypto import Envelope, decrypt, encrypt
from autochannel.secrets.kek import KekProvider

ScopeType = Literal["global", "project"]


@dataclass(frozen=True)
class ScopeRef:
    scope_type: ScopeType
    scope_id: uuid.UUID | None  # None no escopo global


class CredentialView(BaseModel):
    """Forma pública: sem payload, só `last4`."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    scope_type: str
    scope_id: uuid.UUID | None
    provider: str
    kind: str
    label: str
    last4: str
    status: str
    expires_at: datetime | None
    scopes: list[str]


MIN_LENGTH_TO_SHOW_LAST4 = 16  # abaixo disso, mostrar 4 caracteres revela parte grande do segredo


def compute_last4(secret: str) -> str:
    return secret[-4:] if len(secret) >= MIN_LENGTH_TO_SHOW_LAST4 else "****"


def _scope_of(credential: Credential) -> ScopeRef:
    return ScopeRef(cast(ScopeType, credential.scope_type), credential.scope_id)


def _envelope_of(credential: Credential) -> Envelope:
    return Envelope(
        encrypted_payload=credential.encrypted_payload,
        encrypted_dek=credential.encrypted_dek,
        key_version=credential.key_version,
    )


def _aad(scope: ScopeRef, provider: str, kind: str, credential_id: uuid.UUID) -> bytes:
    """Liga o envelope à própria linha (id, escopo, provedor e tipo).

    Cada campo vai com prefixo de tamanho, para não haver ambiguidade entre valores.
    Trocar o envelope de uma credencial para outra linha invalida a decifra.
    """
    parts = [
        scope.scope_type,
        str(scope.scope_id or ""),
        provider,
        kind,
        str(credential_id),
    ]
    return "".join(f"{len(part)}:{part}|" for part in parts).encode()


class CredentialService:
    def __init__(self, session: AsyncSession, kek: KekProvider) -> None:
        self._session = session
        self._kek = kek

    async def store(
        self,
        scope: ScopeRef,
        provider: str,
        kind: str,
        label: str,
        secret: str,
        scopes: list[str] | None = None,
    ) -> CredentialView:
        credential_id = uuid.uuid4()
        envelope = encrypt(
            secret.encode("utf-8"),
            self._kek.get(1),
            _aad(scope, provider, kind, credential_id),
            key_version=1,
        )
        credential = Credential(
            id=credential_id,
            scope_type=scope.scope_type,
            scope_id=scope.scope_id,
            provider=provider,
            kind=kind,
            label=label,
            encrypted_payload=envelope.encrypted_payload,
            encrypted_dek=envelope.encrypted_dek,
            key_version=envelope.key_version,
            last4=compute_last4(secret),
            scopes=list(scopes or []),
        )
        # TODO(F0-T21): auditar a criação (só metadados, nunca o segredo) em audit_logs.
        self._session.add(credential)
        await self._session.flush()
        return CredentialView.model_validate(credential)

    async def get(self, credential_id: uuid.UUID) -> Credential:
        credential = await self._session.get(Credential, credential_id)
        if credential is None:
            raise DomainError(
                code="credential.not_found", title="Credencial não encontrada", status=404
            )
        return credential

    async def replace(self, credential_id: uuid.UUID, secret: str) -> CredentialView:
        credential = await self.get(credential_id)
        scope = _scope_of(credential)
        envelope = encrypt(
            secret.encode("utf-8"),
            self._kek.get(1),
            _aad(scope, credential.provider, credential.kind, credential.id),
            key_version=1,
        )
        credential.encrypted_payload = envelope.encrypted_payload
        credential.encrypted_dek = envelope.encrypted_dek
        credential.key_version = envelope.key_version
        credential.last4 = compute_last4(secret)
        await self._session.flush()
        return CredentialView.model_validate(credential)

    async def reveal(self, credential_id: uuid.UUID) -> str:
        """Uso interno (jobs). A API nunca chama esta função."""
        credential = await self.get(credential_id)
        scope = _scope_of(credential)
        plaintext = decrypt(
            _envelope_of(credential),
            self._kek.get(credential.key_version),
            _aad(scope, credential.provider, credential.kind, credential.id),
        )
        return plaintext.decode("utf-8")

    async def delete(self, credential_id: uuid.UUID) -> None:
        credential = await self.get(credential_id)
        await self._session.delete(credential)
        await self._session.flush()

    async def list_for(self, scope: ScopeRef) -> list[CredentialView]:
        scope_filter = (
            Credential.scope_id.is_(None)
            if scope.scope_id is None
            else Credential.scope_id == scope.scope_id
        )
        statement = (
            select(Credential)
            .where(Credential.scope_type == scope.scope_type, scope_filter)
            .order_by(Credential.created_at, Credential.id)
        )
        rows = (await self._session.execute(statement)).scalars().all()
        return [CredentialView.model_validate(row) for row in rows]
