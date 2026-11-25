"""`S3Storage`: área de troca e backup (F6-T02). `boto3` é síncrono: as chamadas vão em thread."""

import asyncio
import hashlib
import os
import re
import uuid
from pathlib import Path
from typing import Any, Final
from urllib.parse import urlencode

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from autochannel.domain.errors import DomainError
from autochannel.storage.transfer import ObjectInfo

# Só `render/`: o `backup/` é do Litestream, com credencial IAM própria (revisão F6-T02, M1).
ALLOWED_PREFIXES: Final = ("render/",)
# Formato exato de `transfer_key`: render/<project_id>/<job_id>/<name>; impede IDOR entre projetos.
KEY_RE: Final = re.compile(
    r"^render/"
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/"
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/"
    r"(?!\.{1,2}$)[a-z0-9_.-]{1,128}$"
)
MAX_EXPIRY_S: Final = 3600
DEFAULT_TAGS: Final = {"retention": "ephemeral"}  # regra de lifecycle (storage/lifecycle.py)


def _check_key(key: str) -> None:
    if not KEY_RE.match(key):
        raise DomainError(code="storage.invalid_key", title="Chave de objeto inválida", status=422)


def _check_expiry(expires_s: int) -> None:
    if not 1 <= expires_s <= MAX_EXPIRY_S:
        raise DomainError(
            code="storage.invalid_expiry",
            title="Validade da URL fora do limite (1 a 3600 s)",
            status=422,
        )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class S3Storage:
    """Implementa `TransferStore` sobre S3. O cliente é injetável (testes usam `moto`)."""

    def __init__(self, bucket: str, client: Any | None = None) -> None:
        self._bucket = bucket
        # SigV4 explícito: as URLs pré-assinadas trazem X-Amz-Expires (SigV2 não serve aqui).
        self._client = (
            client
            if client is not None
            else boto3.client("s3", config=Config(signature_version="s3v4"))
        )

    async def upload(self, src: Path, key: str, *, tags: dict[str, str] | None = None) -> None:
        _check_key(key)
        merged = {**DEFAULT_TAGS, **(tags or {})}
        extra = {
            "Metadata": {"sha256": await asyncio.to_thread(_sha256, src)},
            "Tagging": urlencode(merged),
        }
        await asyncio.to_thread(
            self._client.upload_file, str(src), self._bucket, key, ExtraArgs=extra
        )

    async def download(self, key: str, dest: Path) -> None:
        _check_key(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        partial = dest.with_name(dest.name + f".{uuid.uuid4().hex}.part")
        try:
            await asyncio.to_thread(self._client.download_file, self._bucket, key, str(partial))
            expected = await self._expected_sha256(key)
            if expected is not None and await asyncio.to_thread(_sha256, partial) != expected:
                raise DomainError(
                    code="storage.checksum_mismatch", title="Arquivo corrompido", status=502
                )
            os.replace(partial, dest)  # nunca deixa destino parcial
        finally:
            if partial.exists():
                partial.unlink()

    async def _expected_sha256(self, key: str) -> str | None:
        info = await self.head(key)
        return info.sha256 if info is not None else None

    async def presign_get(self, key: str, *, expires_s: int = 900) -> str:
        _check_key(key)
        _check_expiry(expires_s)
        return str(
            await asyncio.to_thread(
                self._client.generate_presigned_url,
                "get_object",
                Params={"Bucket": self._bucket, "Key": key},
                ExpiresIn=expires_s,
            )
        )

    async def presign_put(
        self, key: str, *, expires_s: int = 900, content_type: str | None = None
    ) -> str:
        _check_key(key)
        _check_expiry(expires_s)
        params: dict[str, str] = {"Bucket": self._bucket, "Key": key}
        if content_type is not None:
            params["ContentType"] = content_type
        return str(
            await asyncio.to_thread(
                self._client.generate_presigned_url,
                "put_object",
                Params=params,
                ExpiresIn=expires_s,
            )
        )

    async def head(self, key: str) -> ObjectInfo | None:
        _check_key(key)
        try:
            response = await asyncio.to_thread(
                self._client.head_object, Bucket=self._bucket, Key=key
            )
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") in {"404", "NoSuchKey", "NotFound"}:
                return None
            raise
        metadata = response.get("Metadata", {})
        return ObjectInfo(size_bytes=int(response["ContentLength"]), sha256=metadata.get("sha256"))

    async def set_tags(self, key: str, tags: dict[str, str]) -> None:
        _check_key(key)
        tag_set = [{"Key": k, "Value": v} for k, v in tags.items()]
        await asyncio.to_thread(
            self._client.put_object_tagging,
            Bucket=self._bucket,
            Key=key,
            Tagging={"TagSet": tag_set},
        )

    async def delete(self, key: str) -> None:
        _check_key(key)
        await asyncio.to_thread(self._client.delete_object, Bucket=self._bucket, Key=key)
