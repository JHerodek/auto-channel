"""S3Storage contra `moto` (sem AWS real)."""

import hashlib
import uuid
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import boto3
import pytest
from botocore.config import Config
from moto import mock_aws

from autochannel.domain.errors import DomainError
from autochannel.storage.s3 import S3Storage

BUCKET = "autochannel-test"
KEY = f"render/{uuid.uuid4()}/{uuid.uuid4()}/output.mp4"


@pytest.fixture
def s3_storage() -> Iterator[S3Storage]:
    with mock_aws():  # antes de criar o cliente (regra 1 da F6)
        client = boto3.client(
            "s3", region_name="us-east-1", config=Config(signature_version="s3v4")
        )
        client.create_bucket(Bucket=BUCKET)
        yield S3Storage(BUCKET, client=client)


def _file(tmp_path: Path, content: bytes = b"quadros-de-teste") -> Path:
    path = tmp_path / "src.bin"
    path.write_bytes(content)
    return path


async def test_upload_then_head_reports_size_and_sha256(
    s3_storage: S3Storage, tmp_path: Path
) -> None:
    content = b"quadros-de-teste"
    await s3_storage.upload(_file(tmp_path, content), KEY)
    info = await s3_storage.head(KEY)
    assert info is not None
    assert info.size_bytes == len(content)
    assert info.sha256 == hashlib.sha256(content).hexdigest()


async def test_delete_makes_head_return_none(s3_storage: S3Storage, tmp_path: Path) -> None:
    await s3_storage.upload(_file(tmp_path), KEY)
    await s3_storage.delete(KEY)
    assert await s3_storage.head(KEY) is None


@pytest.mark.parametrize("key", ["../x", "projects/abc/file.mp4", "/render/x", "render/../x"])
async def test_invalid_keys_are_refused(s3_storage: S3Storage, key: str) -> None:
    with pytest.raises(DomainError):
        await s3_storage.presign_get(key)


async def test_presign_get_has_signature_and_default_expiry(s3_storage: S3Storage) -> None:
    url = await s3_storage.presign_get(KEY)
    query = parse_qs(urlparse(url).query)
    assert "X-Amz-Signature" in query
    assert query["X-Amz-Expires"] == ["900"]


async def test_expiry_above_one_hour_is_refused(s3_storage: S3Storage) -> None:
    with pytest.raises(DomainError) as error:
        await s3_storage.presign_get(KEY, expires_s=7200)
    assert error.value.code == "storage.invalid_expiry"


async def test_download_writes_the_same_content(s3_storage: S3Storage, tmp_path: Path) -> None:
    content = b"conteudo-do-agente"
    await s3_storage.upload(_file(tmp_path, content), KEY)
    dest = tmp_path / "out" / "copy.bin"
    await s3_storage.download(KEY, dest)
    assert dest.read_bytes() == content
    assert not list(dest.parent.glob("*.part"))


@pytest.mark.parametrize(
    "key",
    [
        f"backup/{uuid.uuid4()}/replica.db",  # Litestream: fora da porta de troca
        f"render/{uuid.uuid4()}/{uuid.uuid4()}/..",
        f"render/{uuid.uuid4()}/{uuid.uuid4()}/a\\b.mp4",
        f"render/other-project/{uuid.uuid4()}/x.mp4",  # não é UUID
        "render/",
    ],
)
async def test_keys_outside_transfer_format_are_refused(s3_storage: S3Storage, key: str) -> None:
    with pytest.raises(DomainError):
        await s3_storage.presign_get(key)


@pytest.mark.parametrize("expires_s", [0, 3601])
async def test_expiry_bounds_are_enforced(s3_storage: S3Storage, expires_s: int) -> None:
    with pytest.raises(DomainError) as error:
        await s3_storage.presign_get(KEY, expires_s=expires_s)
    assert error.value.code == "storage.invalid_expiry"


async def test_presign_put_returns_signed_url(s3_storage: S3Storage) -> None:
    url = await s3_storage.presign_put(KEY, content_type="video/mp4")
    assert "X-Amz-Signature" in parse_qs(urlparse(url).query)


async def test_download_refuses_content_that_does_not_match_sha256(
    s3_storage: S3Storage, tmp_path: Path
) -> None:
    await s3_storage.upload(_file(tmp_path, b"original"), KEY)
    # adultera o conteúdo sem mudar o metadado sha256 enviado no upload
    s3_storage._client.put_object(
        Bucket=BUCKET,
        Key=KEY,
        Body=b"adulterado!",
        Metadata={"sha256": hashlib.sha256(b"original").hexdigest()},
    )
    dest = tmp_path / "out" / "copy.bin"
    with pytest.raises(DomainError) as error:
        await s3_storage.download(KEY, dest)
    assert error.value.code == "storage.checksum_mismatch"
    assert not dest.exists()
    assert not list(dest.parent.glob("*.part"))
