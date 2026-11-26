"""Regras fixas do IaC (ARQUITETURA §2.4) e lifecycle do S3 comparado com lifecycle_rules().

Lê os .tf de infra/aws como texto. Não chama a AWS e não executa o tofu.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[4]
INFRA_AWS = ROOT / "infra" / "aws"
LIFECYCLE_SRC = ROOT / "backend" / "src" / "autochannel" / "storage" / "lifecycle.py"

# Padrões proibidos em qualquer .tf (comentários já removidos).
FORBIDDEN_TEXT: list[tuple[str, str]] = [
    (r"\baws_db_instance\b", "RDS proibido (ARQUITETURA §2.4)"),
    (r"\baws_rds_", "RDS proibido (ARQUITETURA §2.4)"),
    (r"\baws_nat_gateway\b", "NAT Gateway proibido (ARQUITETURA §2.4)"),
    (r"\baws_kms_key\b", "KMS com chave do cliente (CMK) proibido"),
    (r"\bkms_key_id\b", "KMS com chave do cliente proibido"),
    (r"aws:kms", "SSE com KMS proibido (usar AES256)"),
    (r"\bvpc_config\b", "Lambda não pode ter vpc_config (regra fixa)"),
    (r"cpu_credits\s*=\s*\"unlimited\"", "EC2 precisa estar em modo standard"),
    (r"\baws_iam_access_key\b", "chave de acesso IAM proibida (usar papel da instância)"),
    (r"force_destroy\s*=\s*true", "force_destroy ligado (o guia exige desligado)"),
]

# Ações de Resource = "*" permitidas (somente estas).
ALLOWED_WILDCARD_RESOURCE_ACTIONS = ("ssm:",)
ALLOWED_WILDCARD_RESOURCE_EXACT = ("logs:CreateLogGroup",)


def strip_comments(text: str) -> str:
    """Remove comentários `#` e linhas que começam com `//`."""
    text = re.sub(r"(?m)#.*$", "", text)
    return re.sub(r"(?m)^\s*//.*$", "", text)


def _match_close(text: str, open_idx: int) -> int:
    depth = 0
    for i in range(open_idx, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return i
    raise ValueError("bloco sem fechamento")


def blocks(text: str, header: str) -> Iterator[str]:
    """Blocos cujo cabeçalho casa com `header` (a regex deve terminar em `\\{`)."""
    for m in re.finditer(header, text):
        yield text[m.start() : _match_close(text, m.end() - 1) + 1]


def enclosing(text: str, pos: int) -> str:
    """Objeto/bloco `{...}` mais interno que contém `pos`."""
    depth = 0
    for i in range(pos - 1, -1, -1):
        c = text[i]
        if c == "}":
            depth += 1
        elif c == "{":
            if depth == 0:
                return text[i : _match_close(text, i) + 1]
            depth -= 1
    return text


def _int(block: str, key: str) -> int | None:
    m = re.search(rf"\b{key}\s*=\s*(\d+)", block)
    return int(m.group(1)) if m else None


def _actions(stmt: str) -> list[str]:
    m = re.search(r'Action\s*=\s*(\[[^\]]*\]|"[^"]*")', stmt)
    return re.findall(r'"([^"]+)"', m.group(1)) if m else []


def _ingress_violations(name: str, block: str) -> list[str]:
    if "0.0.0.0/0" not in block:
        return []
    fp, tp = _int(block, "from_port"), _int(block, "to_port")
    if fp in (80, 443) and tp == fp:
        return []
    return [f"{name}: entrada 0.0.0.0/0 fora das portas 80/443"]


def violations(files: dict[str, str]) -> list[str]:
    """Lista as violações das regras fixas nos textos de .tf dados (nome -> conteúdo)."""
    found: list[str] = []
    for name, raw in files.items():
        text = strip_comments(raw)
        for pattern, message in FORBIDDEN_TEXT:
            if re.search(pattern, text):
                found.append(f"{name}: {message}")
        for block in blocks(text, r'resource\s+"aws_eip"\s+"[^"]+"\s*\{'):
            if not re.search(r'domain\s*=\s*"vpc"', block):
                found.append(f'{name}: aws_eip sem domain = "vpc"')
        for block in blocks(text, r"\bingress\s*\{"):
            found.extend(_ingress_violations(name, block))
        for block in blocks(text, r'resource\s+"aws_security_group_rule"\s+"[^"]+"\s*\{'):
            if re.search(r'type\s*=\s*"ingress"', block):
                found.extend(_ingress_violations(name, block))
        if re.search(r'Action\s*=\s*\[?\s*"\*"', text):
            found.append(f'{name}: Action = "*" proibido')
        for m in re.finditer(r'Resource\s*=\s*\[?\s*"\*"', text):
            actions = _actions(enclosing(text, m.start()))
            allowed = bool(actions) and all(
                a.startswith(ALLOWED_WILDCARD_RESOURCE_ACTIONS)
                or a in ALLOWED_WILDCARD_RESOURCE_EXACT
                for a in actions
            )
            if not allowed:
                found.append(f'{name}: Resource = "*" fora de ssm:/logs:CreateLogGroup')
    return found


CLEAN_TF = """
# aws_db_instance e aws_kms_key citados em comentário são ignorados
resource "aws_eip" "ip" {
  domain   = "vpc"
  instance = "i-0000"
}
resource "aws_security_group" "web" {
  ingress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  ingress {
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = ["10.0.0.0/8"]
  }
}
resource "aws_iam_role_policy" "p" {
  policy = jsonencode({
    Statement = [
      {
        Effect = "Allow",
        Action = ["ssm:GetParameter"],
        Resource = "arn:aws:ssm:us-east-1:000000000000:parameter/auto-channel/*",
      },
      { Effect = "Allow", Action = ["logs:CreateLogGroup"], Resource = "*" },
    ]
  })
}
"""


def _iam_policy(statement_fields: str) -> str:
    return (
        'resource "aws_iam_role_policy" "p" {\n  policy = jsonencode({ Statement = '
        f'[{{ Effect = "Allow", {statement_fields} }}] }})\n}}'
    )


VIOLATIONS: list[tuple[str, str]] = [
    ('resource "aws_db_instance" "db" {\n  engine = "postgres"\n}', "RDS"),
    ('resource "aws_rds_cluster" "c" {\n}', "RDS"),
    ('resource "aws_nat_gateway" "n" {\n  subnet_id = "x"\n}', "NAT"),
    ('resource "aws_kms_key" "k" {\n}', "KMS"),
    ('resource "aws_ebs_volume" "v" {\n  kms_key_id = "x"\n}', "KMS"),
    (
        'resource "aws_s3_bucket_server_side_encryption_configuration" "e" {\n'
        '  rule { apply_server_side_encryption_by_default { sse_algorithm = "aws:kms" } }\n}',
        "KMS",
    ),
    (
        'resource "aws_lambda_function" "f" {\n  vpc_config {\n    subnet_ids = []\n  }\n}',
        "vpc_config",
    ),
    ('resource "aws_eip" "ip" {\n  instance = "i-0000"\n}', 'domain = "vpc"'),
    (
        'resource "aws_instance" "i" {\n  credit_specification {\n'
        '    cpu_credits = "unlimited"\n  }\n}',
        "standard",
    ),
    (
        'resource "aws_security_group" "s" {\n  ingress {\n'
        "    from_port   = 22\n    to_port     = 22\n"
        '    protocol    = "tcp"\n    cidr_blocks = ["0.0.0.0/0"]\n  }\n}',
        "80/443",
    ),
    (_iam_policy('Action = "*", Resource = "arn:aws:s3:::b/*"'), 'Action = "*"'),
    (_iam_policy('Action = ["s3:GetObject"], Resource = "*"'), "Resource"),
    (_iam_policy('Action = ["ssm:GetParameter", "s3:PutObject"], Resource = "*"'), "Resource"),
    ('resource "aws_iam_access_key" "k" {\n  user = "u"\n}', "chave de acesso"),
    ('resource "aws_s3_bucket" "b" {\n  force_destroy = true\n}', "force_destroy"),
]


@pytest.mark.parametrize(("snippet", "expected"), VIOLATIONS)
def test_violation_is_detected(snippet: str, expected: str) -> None:
    found = violations({"caso.tf": snippet})
    assert any(expected in item for item in found), found


def test_clean_snippet_has_no_violation() -> None:
    assert violations({"ok.tf": CLEAN_TF}) == []


def test_infra_respects_fixed_rules() -> None:
    files = {
        str(p.relative_to(ROOT)): p.read_text(encoding="utf-8")
        for p in sorted(INFRA_AWS.glob("**/*.tf"))
    }
    assert violations(files) == []


def test_gitignore_protects_state_and_variables() -> None:
    lines = {
        line.strip() for line in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    }
    for pattern in ("infra/aws/.terraform/", "*.tfstate", "*.tfstate.*", "*.tfvars", "crash.log"):
        assert pattern in lines, pattern


def _pairs(obj: Any) -> Iterator[tuple[str, Any]]:
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield key, value
            yield from _pairs(value)
    elif isinstance(obj, list):
        for item in obj:
            yield from _pairs(item)


def test_s3_lifecycle_matches_lifecycle_rules() -> None:
    if not LIFECYCLE_SRC.exists():
        pytest.skip("lifecycle.py ainda não existe")
    from autochannel.storage.lifecycle import lifecycle_rules

    rules = lifecycle_rules()
    s3_text = strip_comments((INFRA_AWS / "s3.tf").read_text(encoding="utf-8"))
    assert "kms" not in s3_text.lower()
    lc_blocks = list(
        blocks(s3_text, r'resource\s+"aws_s3_bucket_lifecycle_configuration"\s+"[^"]+"\s*\{')
    )
    assert len(lc_blocks) == 1
    lc = lc_blocks[0]

    # Três regras, todas com 1 dia (expiração ou aborto de multipart).
    tf_days = sorted(int(v) for _, v in re.findall(r"(days|days_after_initiation)\s*=\s*(\d+)", lc))
    rule_days = sorted(int(v) for k, v in _pairs(rules) if k in {"Days", "DaysAfterInitiation"})
    assert len(rules) == 3
    assert tf_days == [1, 1, 1]
    assert rule_days == [1, 1, 1]

    # Mesmos prefixos não vazios.
    tf_prefixes = set(re.findall(r'prefix\s*=\s*"([^"]+)"', lc))
    rule_prefixes = {v for k, v in _pairs(rules) if k == "Prefix" and v}
    assert tf_prefixes == rule_prefixes == {"render/"}

    # Tag de descarte e nenhuma regra para backup/ (Litestream).
    rules_text = str(rules)
    assert "retention" in lc
    assert "ephemeral" in lc
    assert "retention" in rules_text
    assert "ephemeral" in rules_text
    assert "backup/" not in lc
    assert "backup/" not in rules_text
