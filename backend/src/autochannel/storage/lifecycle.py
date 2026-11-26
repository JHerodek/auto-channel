"""Regras de lifecycle do bucket S3 como dado (F6-T02).

Única definição: o OpenTofu (`infra/aws/s3.tf`) e os testes leem daqui, para não divergir.
O prefixo `backup/` (Litestream) não entra em nenhuma regra de expiração.
"""

from typing import Any

RENDER_PREFIX = "render/"
EPHEMERAL_TAG = {"Key": "retention", "Value": "ephemeral"}


def lifecycle_rules() -> list[dict[str, Any]]:
    """Regras no formato de `put_bucket_lifecycle_configuration` (lista de `Rules`)."""
    return [
        {
            "ID": "render-1d",
            "Status": "Enabled",
            "Filter": {"Prefix": RENDER_PREFIX},
            "Expiration": {"Days": 1},
        },
        {
            "ID": "ephemeral-1d",
            "Status": "Enabled",
            "Filter": {"Tag": EPHEMERAL_TAG},
            "Expiration": {"Days": 1},
        },
        {
            "ID": "abort-multipart",
            "Status": "Enabled",
            "Filter": {"Prefix": ""},
            "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 1},
        },
    ]
