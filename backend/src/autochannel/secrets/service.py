"""Serviço de credenciais: cifra, decifra para jobs internos e nunca expõe o segredo."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.audit.service import LOCAL_ACTOR_ID, record
from autochannel.db.base import utcnow
from autochannel.db.models.credential import Credential
from autochannel.domain.errors import DomainError
from autochannel.secrets.crypto import Envelope, decrypt, encrypt
from autochannel.secrets.errors import SecretsError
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


def _audit_view(credential: Credential) -> dict[str, object]:
    """Só metadados para a auditoria: nunca o segredo nem o envelope."""
    return {
        "scope_type": credential.scope_type,
        "provider": credential.provider,
        "kind": credential.kind,
        "label": credential.label,
        "last4": credential.last4,
    }


async def _audit(
    session: AsyncSession,
    action: str,
    credential: Credential,
    before: dict[str, object] | None = None,
    after: dict[str, object] | None = None,
    ip: str | None = None,
) -> None:
    project_id = credential.scope_id if credential.scope_type == "project" else None
    await record(
        session,
        actor_type="user",
        actor_id=LOCAL_ACTOR_ID,
        ip=ip,
        project_id=project_id,
        action=action,
        entity="credential",
        entity_id=str(credential.id),
        now=utcnow(),
        before=before,
        after=after,
    )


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
    def __init__(self, session: AsyncSession, kek: KekProvider, ip: str | None = None) -> None:
        self._session = session
        self._kek = kek
        self._ip = ip  # IP de quem pediu, só para a auditoria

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
        self._session.add(credential)
        await self._session.flush()
        await _audit(
            self._session,
            "credential.store",
            credential,
            after=_audit_view(credential),
            ip=self._ip,
        )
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
        before = _audit_view(credential)
        credential.last4 = compute_last4(secret)
        await self._session.flush()
        await _audit(
            self._session,
            "credential.replace",
            credential,
            before=before,
            after=_audit_view(credential),
            ip=self._ip,
        )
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
        await _audit(
            self._session,
            "credential.delete",
            credential,
            before=_audit_view(credential),
            ip=self._ip,
        )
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


INVALID_STATUS = "invalid"
ACTIVE_STATUS = "active"


async def verify_kek(session: AsyncSession, kek: KekProvider) -> bool:
    """Startup (F2-T14): confere se a KEK atual lê as credenciais. Devolve `True` se não lê.

    Se não lê, marca **todas** as credenciais como `invalid` e grava uma linha de auditoria
    `credential.kek_mismatch`. Nada é apagado. Sem `APP_MASTER_KEY` não há o que concluir.
    """
    credential = (
        await session.execute(select(Credential).order_by(Credential.created_at).limit(1))
    ).scalar_one_or_none()
    if credential is None:
        return False
    try:
        key = kek.get(credential.key_version)
    except SecretsError as exc:
        if exc.code == "secrets.missing_master_key":
            return False
        raise
    try:
        decrypt(
            _envelope_of(credential),
            key,
            _aad(_scope_of(credential), credential.provider, credential.kind, credential.id),
        )
    except SecretsError:
        pass
    else:
        return False
    everyone = (await session.execute(select(Credential))).scalars().all()
    for row in everyone:
        row.status = INVALID_STATUS
    await session.flush()
    await _audit(
        session,
        "credential.kek_mismatch",
        credential,
        after={"credentials_marked_invalid": len(everyone)},
    )
    return True


async def reactivate(session: AsyncSession, credential: Credential) -> None:
    """Revalidação explícita: a credencial voltou a ser lida, então volta a `active`."""
    if credential.status == INVALID_STATUS:
        credential.status = ACTIVE_STATUS
        await session.flush()


async def needs_reconnect(session: AsyncSession) -> bool:
    found = (
        await session.execute(
            select(Credential.id).where(Credential.status == INVALID_STATUS).limit(1)
        )
    ).first()
    return found is not None
