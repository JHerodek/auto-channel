"""`S3Storage`: área de troca `render/` e backup `backup/` em um bucket S3 (F6).

`boto3` é síncrono: cada chamada roda em `asyncio.to_thread`. O cliente é injetável
(testes usam `moto`, nunca a AWS). URLs pré-assinadas têm validade máxima de 1 h.
"""

import asyncio
import hashlib
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from botocore.exceptions import ClientError

from autochannel.domain.errors import DomainError
from autochannel.storage.transfer import ALLOWED_PREFIXES, ObjectInfo

MAX_EXPIRES_S = 3600
_MISSING_CODES = frozenset({"404", "NoSuchKey", "NotFound"})
_COPY_BLOCK = 1024 * 1024


def _invalid_key(key: str) -> DomainError:
    return DomainError(
        code="storage.invalid_key",
        title="Chave de armazenamento inválida",
        status=400,
        detail="A chave precisa estar em render/ ou backup/, sem '..' nem caminho absoluto.",
    )


def _check_key(key: str) -> None:
    if not key.startswith(ALLOWED_PREFIXES) or ".." in key.split("/") or "\\" in key:
        raise _invalid_key(key)
    if key.startswith("/") or "//" in key or key.endswith("/"):
        raise _invalid_key(key)


def _check_expiry(expires_s: int) -> None:
    if not 1 <= expires_s <= MAX_EXPIRES_S:
        raise DomainError(
            code="storage.invalid_expiry",
            title="Validade de URL fora do limite",
            status=400,
            detail=f"A validade precisa estar entre 1 e {MAX_EXPIRES_S} segundos.",
        )


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as reader:
        for block in iter(lambda: reader.read(_COPY_BLOCK), b""):
            digest.update(block)
    return digest.hexdigest()


class S3Storage:
    def __init__(self, bucket: str, client: Any | None = None) -> None:
        if not bucket:
            raise DomainError(
                code="storage.s3_not_configured",
                title="Bucket S3 não configurado",
                status=500,
                detail="Defina S3_BUCKET para usar a área de troca.",
            )
        self._bucket = bucket
        if client is None:
            import boto3
            from botocore.config import Config

            client = boto3.client("s3", config=Config(signature_version="s3v4"))
        self._client = client

    async def upload(self, src: Path, key: str, *, tags: dict[str, str] | None = None) -> None:
        _check_key(key)
        sha = await asyncio.to_thread(_sha256_file, src)
        extra: dict[str, Any] = {"Metadata": {"sha256": sha}}
        if tags:
            extra["Tagging"] = urlencode(tags)
        await asyncio.to_thread(
            self._client.upload_file, str(src), self._bucket, key, ExtraArgs=extra
        )

    async def download(self, key: str, dest: Path) -> None:
        _check_key(key)
        partial = dest.with_name(dest.name + ".part")
        dest.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(self._client.download_file, self._bucket, key, str(partial))
        os.replace(partial, dest)

    async def presign_get(self, key: str, *, expires_s: int = 900) -> str:
        _check_key(key)
        _check_expiry(expires_s)
        return await asyncio.to_thread(
            self._client.generate_presigned_url,
            "get_object",
            Params={"Bucket": self._bucket, "Key": key},
            ExpiresIn=expires_s,
        )

    async def presign_put(
        self, key: str, *, expires_s: int = 900, content_type: str | None = None
    ) -> str:
        _check_key(key)
        _check_expiry(expires_s)
        params: dict[str, str] = {"Bucket": self._bucket, "Key": key}
        if content_type:
            params["ContentType"] = content_type
        return await asyncio.to_thread(
            self._client.generate_presigned_url,
            "put_object",
            Params=params,
            ExpiresIn=expires_s,
        )

    async def head(self, key: str) -> ObjectInfo | None:
        _check_key(key)
        try:
            response = await asyncio.to_thread(
                self._client.head_object, Bucket=self._bucket, Key=key
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in _MISSING_CODES:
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
