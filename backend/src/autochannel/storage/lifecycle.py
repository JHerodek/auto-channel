"""Regras de lifecycle do bucket de transferência (F6-T02, ARQUITETURA §2.4), como dado.

O OpenTofu (F6-T04a) cria o bucket com esta mesma definição: o teste de T04a compara os números.
O prefixo `backup/` (Litestream) não entra em nenhuma regra de expiração.
"""

from typing import Any


def lifecycle_rules() -> list[dict[str, Any]]:
    return [
        {
            "ID": "render-1d",
            "Status": "Enabled",
            "Filter": {"Prefix": "render/"},
            "Expiration": {"Days": 1},
        },
        {
            "ID": "ephemeral-1d",
            "Status": "Enabled",
            "Filter": {
                "And": {
                    "Prefix": "render/",
                    "Tags": [{"Key": "retention", "Value": "ephemeral"}],
                }
            },
            "Expiration": {"Days": 1},
        },
        {
            "ID": "abort-multipart",
            "Status": "Enabled",
            "Filter": {"Prefix": ""},
            "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 1},
        },
    ]
