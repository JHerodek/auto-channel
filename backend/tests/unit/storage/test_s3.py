import hashlib
import uuid
from pathlib import Path

import boto3
import pytest
from botocore.config import Config
from moto import mock_aws

from autochannel.domain.errors import DomainError
from autochannel.storage.s3 import S3Storage
from autochannel.storage.transfer import transfer_key

BUCKET = "auto-channel-test"
S3_CONFIG = Config(signature_version="s3v4")


@pytest.fixture
def s3_store() -> S3Storage:
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1", config=S3_CONFIG)
        client.create_bucket(Bucket=BUCKET)
        yield S3Storage(BUCKET, client=client)


def _write(tmp_path: Path, content: bytes) -> Path:
    path = tmp_path / "src.bin"
    path.write_bytes(content)
    return path


async def test_upload_then_head_reports_size_and_sha256(
    s3_store: S3Storage, tmp_path: Path
) -> None:
    content = b"frames" * 1000
    src = _write(tmp_path, content)
    await s3_store.upload(src, "render/p/j/input0.mp4")
    info = await s3_store.head("render/p/j/input0.mp4")
    assert info is not None
    assert info.size_bytes == len(content)
    assert info.sha256 == hashlib.sha256(content).hexdigest()


async def test_delete_then_head_is_none(s3_store: S3Storage, tmp_path: Path) -> None:
    await s3_store.upload(_write(tmp_path, b"x"), "render/p/j/output.mp4")
    await s3_store.delete("render/p/j/output.mp4")
    assert await s3_store.head("render/p/j/output.mp4") is None


@pytest.mark.parametrize(
    "key", ["../x", "render/../../x", "projects/p/a.mp4", "/render/x", "render//x"]
)
async def test_rejects_keys_outside_transfer_prefixes(s3_store: S3Storage, key: str) -> None:
    with pytest.raises(DomainError) as info:
        await s3_store.presign_get(key)
    assert info.value.code == "storage.invalid_key"


async def test_presign_get_has_signature_and_expiry(s3_store: S3Storage) -> None:
    url = await s3_store.presign_get("render/p/j/output.mp4", expires_s=900)
    assert "X-Amz-Signature=" in url
    assert "X-Amz-Expires=900" in url


async def test_expiry_above_one_hour_is_refused(s3_store: S3Storage) -> None:
    with pytest.raises(DomainError) as info:
        await s3_store.presign_get("render/p/j/output.mp4", expires_s=7200)
    assert info.value.code == "storage.invalid_expiry"


async def test_download_writes_same_content(s3_store: S3Storage, tmp_path: Path) -> None:
    content = b"\x00\x01segment"
    await s3_store.upload(_write(tmp_path, content), "render/p/j/output.mp4")
    dest = tmp_path / "out" / "output.mp4"
    await s3_store.download("render/p/j/output.mp4", dest)
    assert dest.read_bytes() == content
    assert not dest.with_name("output.mp4.part").exists()


def test_transfer_key_rejects_path_traversal() -> None:
    project_id = uuid.uuid4()
    job_id = uuid.uuid4()
    assert (
        transfer_key(project_id, job_id, "input0.mp4") == f"render/{project_id}/{job_id}/input0.mp4"
    )
    with pytest.raises(DomainError):
        transfer_key(project_id, job_id, "../x")
