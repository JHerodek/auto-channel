"""Fixtures de AWS falsa (moto) para os testes de agente: nunca há rede nem credencial real."""

from collections.abc import Iterator
from typing import Any

import boto3
import pytest
from botocore.config import Config
from moto import mock_aws

from tests.integration.agent.support import AGENT_BUCKET

AGENT_REGION = "us-east-1"


@pytest.fixture
def aws_fake_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Credenciais inventadas, para o moto e o SigV4 das URLs pré-assinadas."""
    values = {
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "AWS_SECURITY_TOKEN": "testing",
        "AWS_SESSION_TOKEN": "testing",
        "AWS_DEFAULT_REGION": AGENT_REGION,
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)


@pytest.fixture
def agent_s3(aws_fake_env: None) -> Iterator[Any]:
    """Bucket da área de troca dentro do moto. O cliente é criado dentro do `mock_aws`."""
    with mock_aws():
        client = boto3.client(
            "s3", region_name=AGENT_REGION, config=Config(signature_version="s3v4")
        )
        client.create_bucket(Bucket=AGENT_BUCKET)
        yield client
