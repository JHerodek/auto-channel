"""Regras fixas do IaC da F6 (ARQUITETURA §2.4; ficha F6-T04a).

Lê os `.tf` de `infra/aws/` como texto e falha se aparecer algo que a arquitetura proíbe:
RDS, NAT Gateway, KMS com chave do cliente (CMK), `vpc_config`, EC2 em modo `unlimited`,
porta aberta ao mundo fora de 80/443 e permissões IAM amplas demais.

Os casos em string provam que o detector funciona; o caso com os arquivos reais prova
que o IaC do repositório respeita as regras.
"""

import re
from collections.abc import Mapping
from pathlib import Path

import pytest

IAC_DIR = Path(__file__).resolve().parents[4] / "infra" / "aws"
WORLD_CIDR = "0.0.0.0/0"
WEB_PORTS = {80, 443}
LIFECYCLE_HEADER = r'resource\s+"aws_s3_bucket_lifecycle_configuration"\s+"[^"]+"\s*\{'

FORBIDDEN_PATTERNS: list[tuple[str, str]] = [
    (r"\baws_db_instance\b", "RDS proibido (aws_db_instance): o banco é SQLite no EBS"),
    (r"\baws_rds_", "RDS proibido (aws_rds_*): o banco é SQLite no EBS"),
    (r"\baws_nat_gateway\b", "NAT Gateway proibido (ARQUITETURA §2.4)"),
    (r"\baws_kms_key\b", "KMS com chave do cliente (CMK) proibido"),
    (r"\bkms_key_id\b", "kms_key_id proibido: nada de CMK"),
    (r"aws:kms", "SSE aws:kms proibido: use SSE-S3 (AES256)"),
    (r"\bvpc_config\b", "vpc_config proibido: a função Lambda fica fora de VPC"),
    (r'\bcpu_credits\s*=\s*"unlimited"', "EC2 em cpu_credits unlimited proibido: use standard"),
]


def strip_comments(source: str) -> str:
    """Remove comentários HCL (`#`, `//`, `/* */`) fora de strings entre aspas."""
    out: list[str] = []
    i = 0
    in_string = False
    while i < len(source):
        ch = source[i]
        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < len(source):
                out.append(source[i + 1])
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
        elif ch == '"':
            in_string = True
            out.append(ch)
            i += 1
        elif ch == "#" or source.startswith("//", i):
            end = source.find("\n", i)
            if end == -1:
                break
            i = end
        elif source.startswith("/*", i):
            end = source.find("*/", i + 2)
            if end == -1:
                break
            out.append("\n" * source.count("\n", i, end))
            i = end + 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def extract_blocks(text: str, header: str) -> list[str]:
    """Devolve o corpo de cada bloco cujo cabeçalho casa com `header` (regex que termina em `{`)."""
    blocks: list[str] = []
    for match in re.finditer(header, text):
        start = match.end() - 1
        depth = 0
        for pos in range(start, len(text)):
            if text[pos] == "{":
                depth += 1
            elif text[pos] == "}":
                depth -= 1
                if depth == 0:
                    blocks.append(text[start : pos + 1])
                    break
        else:
            blocks.append(text[start:])
    return blocks


def _port(block: str, name: str) -> int | None:
    match = re.search(rf"\b{name}\s*=\s*(\d+)", block)
    return int(match.group(1)) if match else None


def _world_open_port_violations(text: str) -> list[str]:
    """Regras `ingress` (bloco inline e recurso separado) com 0.0.0.0/0 fora de 80/443."""
    problems: list[str] = []
    rule_blocks = extract_blocks(text, r"\bingress\s*\{") + extract_blocks(
        text, r'resource\s+"aws_vpc_security_group_ingress_rule"\s+"[^"]+"\s*\{'
    )
    for block in rule_blocks:
        if WORLD_CIDR not in block:
            continue
        from_port = _port(block, "from_port")
        to_port = _port(block, "to_port")
        if from_port is None or to_port is None or from_port != to_port:
            problems.append(f"{WORLD_CIDR} sem porta única: {block.strip()[:80]!r}")
        elif from_port not in WEB_PORTS:
            problems.append(f"{WORLD_CIDR} aberto na porta {from_port} (só 80 e 443)")
    return problems


def _eip_violations(text: str) -> list[str]:
    blocks = extract_blocks(text, r'resource\s+"aws_eip"\s+"[^"]+"\s*\{')
    return [
        'aws_eip sem domain = "vpc"'
        for block in blocks
        if not re.search(r'\bdomain\s*=\s*"vpc"', block)
    ]


def find_violations(files: Mapping[str, str]) -> list[str]:
    """Lista as violações das regras fixas.

    `files` mapeia o nome do arquivo para o texto dele, já sem comentários.
    """
    problems: list[str] = []
    for name, text in sorted(files.items()):
        for pattern, message in FORBIDDEN_PATTERNS:
            if re.search(pattern, text):
                problems.append(f"{name}: {message}")
        problems.extend(f"{name}: {p}" for p in _eip_violations(text))
        problems.extend(f"{name}: {p}" for p in _world_open_port_violations(text))
    return problems


def load_iac_files() -> dict[str, str]:
    """Lê todos os `.tf` de infra/aws/ (sem pastas `.terraform`), sem comentários."""
    if not IAC_DIR.is_dir():
        return {}
    return {
        str(path.relative_to(IAC_DIR)): strip_comments(path.read_text(encoding="utf-8"))
        for path in sorted(IAC_DIR.rglob("*.tf"))
        if ".terraform" not in path.parts
    }


CLEAN_SNIPPET = """
# aws_db_instance e aws_nat_gateway em comentário não contam
resource "aws_instance" "app" {
  instance_type = "t3.micro"
  credit_specification {
    cpu_credits = "standard"
  }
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
    cidr_blocks = ["203.0.113.7/32"]
  }
}

resource "aws_eip" "app" {
  domain = "vpc"
}
"""


def test_clean_snippet_has_no_violations() -> None:
    assert find_violations({"main.tf": strip_comments(CLEAN_SNIPPET)}) == []


def test_comments_do_not_trigger_rules() -> None:
    source = (
        '// resource "aws_db_instance" "x" {}\n'
        "# vpc_config { subnet_ids = [] }\n"
        "/* aws_kms_key */\n"
        'variable "name" { default = "ok" }\n'
    )
    assert find_violations({"main.tf": strip_comments(source)}) == []


@pytest.mark.parametrize(
    ("snippet", "expected"),
    [
        ('resource "aws_db_instance" "db" {\n}\n', "RDS proibido"),
        ('resource "aws_rds_cluster" "db" {\n}\n', "RDS proibido"),
        ('resource "aws_nat_gateway" "nat" {\n}\n', "NAT Gateway proibido"),
        ('resource "aws_kms_key" "k" {\n}\n', "CMK"),
        ('data "aws_kms_key" "k" {\n}\n', "CMK"),
        ('root_block_device {\n  kms_key_id = "x"\n}\n', "kms_key_id"),
        ('sse_algorithm = "aws:kms"\n', "aws:kms"),
        ('resource "aws_lambda_function" "f" {\n  vpc_config {\n  }\n}\n', "vpc_config"),
        ('credit_specification {\n  cpu_credits = "unlimited"\n}\n', "unlimited"),
        ('resource "aws_eip" "e" {\n  instance = "i"\n}\n', "aws_eip sem domain"),
        ('resource "aws_eip" "e" {\n  domain = "standard"\n}\n', "aws_eip sem domain"),
        (
            'resource "aws_security_group" "s" {\n  ingress {\n    from_port = 22\n'
            '    to_port = 22\n    protocol = "tcp"\n    cidr_blocks = ["0.0.0.0/0"]\n  }\n}\n',
            "porta 22",
        ),
        (
            'resource "aws_security_group" "s" {\n  ingress {\n    from_port = 0\n'
            '    to_port = 65535\n    protocol = "-1"\n    cidr_blocks = ["0.0.0.0/0"]\n  }\n}\n',
            "sem porta única",
        ),
        (
            'resource "aws_vpc_security_group_ingress_rule" "r" {\n  from_port = 3306\n'
            '  to_port = 3306\n  ip_protocol = "tcp"\n  cidr_ipv4 = "0.0.0.0/0"\n}\n',
            "porta 3306",
        ),
    ],
)
def test_each_forbidden_pattern_is_detected(snippet: str, expected: str) -> None:
    problems = find_violations({"bad.tf": strip_comments(snippet)})
    assert problems, f"nenhuma violação para: {snippet!r}"
    assert any(expected in problem for problem in problems), problems


def test_world_open_http_and_https_are_allowed() -> None:
    snippet = (
        'resource "aws_vpc_security_group_ingress_rule" "web" {\n  from_port = 80\n'
        '  to_port = 80\n  ip_protocol = "tcp"\n  cidr_ipv4 = "0.0.0.0/0"\n}\n'
        'resource "aws_vpc_security_group_ingress_rule" "tls" {\n  from_port = 443\n'
        '  to_port = 443\n  ip_protocol = "tcp"\n  cidr_ipv4 = "0.0.0.0/0"\n}\n'
    )
    assert find_violations({"web.tf": strip_comments(snippet)}) == []


def test_real_iac_respects_fixed_rules() -> None:
    assert find_violations(load_iac_files()) == []


def _s3_text() -> str:
    return load_iac_files().get("s3.tf", "")


def test_s3_lifecycle_matches_lifecycle_rules() -> None:
    """Os números do lifecycle do .tf são os de lifecycle_rules() (F6-T02)."""
    from autochannel.storage.lifecycle import lifecycle_rules

    lifecycle_block = extract_blocks(_s3_text(), LIFECYCLE_HEADER)
    assert len(lifecycle_block) == 1
    tf_rules = extract_blocks(lifecycle_block[0], r"\brule\s*\{")
    # 3 regras de lifecycle_rules() + 1 regra só do IaC (versões antigas de backup/, Litestream).
    assert len(tf_rules) == len(lifecycle_rules()) + 1 == 4

    expected_expiry = sorted(
        r["Expiration"]["Days"] for r in lifecycle_rules() if "Expiration" in r
    )
    tf_expiry = sorted(
        int(m.group(1))
        for block in tf_rules
        for m in re.finditer(r"\bexpiration\s*\{\s*days\s*=\s*(\d+)", block)
    )
    assert tf_expiry == expected_expiry == [1, 1]

    expected_abort = [
        r["AbortIncompleteMultipartUpload"]["DaysAfterInitiation"]
        for r in lifecycle_rules()
        if "AbortIncompleteMultipartUpload" in r
    ]
    tf_abort = [
        int(m.group(1))
        for block in tf_rules
        for m in re.finditer(r"days_after_initiation\s*=\s*(\d+)", block)
    ]
    assert tf_abort == expected_abort == [1]


def test_s3_lifecycle_never_expires_current_backup_objects() -> None:
    """A versão atual de backup/ nunca expira; só as versões antigas somem em 7 dias."""
    lifecycle_block = extract_blocks(_s3_text(), LIFECYCLE_HEADER)
    assert lifecycle_block
    backup_rules = [r for r in re.split(r"\n\s*rule\s*\{", lifecycle_block[0]) if "backup/" in r]
    assert len(backup_rules) == 1
    assert "noncurrent_version_expiration" in backup_rules[0]
    assert not re.search(r"(?<![_\w])expiration\s*\{", backup_rules[0])


def test_s3_bucket_has_versioning_enabled() -> None:
    assert re.search(
        r'resource "aws_s3_bucket_versioning".*?status\s*=\s*"Enabled"', _s3_text(), re.S
    )


def test_s3_has_public_block_sse_and_tls_policy() -> None:
    text = _s3_text()
    public_block = extract_blocks(
        text, r'resource\s+"aws_s3_bucket_public_access_block"\s+"[^"]+"\s*\{'
    )
    assert len(public_block) == 1
    for flag in (
        "block_public_acls",
        "block_public_policy",
        "ignore_public_acls",
        "restrict_public_buckets",
    ):
        assert re.search(rf"\b{flag}\s*=\s*true\b", public_block[0]), flag

    assert re.search(r'sse_algorithm\s*=\s*"AES256"', text)
    assert re.search(r'object_ownership\s*=\s*"BucketOwnerEnforced"', text)
    assert re.search(r'"aws:SecureTransport"', text)
    assert "kms" not in text.lower()


IAM_WILDCARD_EXCEPTIONS = ("ssm:", "logs:CreateLogGroup")


def _string_list(block: str, key: str) -> list[str]:
    match = re.search(rf"\b{key}\s*=\s*\[([^\]]*)\]", block)
    return re.findall(r'"([^"]*)"', match.group(1)) if match else []


def iam_wildcard_violations(text: str) -> list[str]:
    """Ação ou recurso `*` fora das exceções (ssm:* e logs:CreateLogGroup)."""
    problems: list[str] = []
    for statement in extract_blocks(text, r"\bstatement\s*\{"):
        actions = _string_list(statement, "actions")
        resources = _string_list(statement, "resources")
        for action in actions:
            if action == "*" or action.endswith(":*"):
                problems.append(f"ação ampla demais: {action}")
        if "*" in resources:
            for action in actions:
                if not action.startswith(IAM_WILDCARD_EXCEPTIONS):
                    problems.append(f'Resource "*" com {action}')
    return problems


def test_iam_has_no_wildcard_actions_or_resources() -> None:
    text = load_iac_files().get("iam.tf", "")
    assert text, "iam.tf precisa existir"
    assert iam_wildcard_violations(text) == []


def test_iam_wildcard_detector_flags_data_actions_on_star() -> None:
    snippet = strip_comments(
        'data "aws_iam_policy_document" "x" {\n  statement {\n'
        '    actions   = ["s3:GetObject"]\n    resources = ["*"]\n  }\n}\n'
    )
    assert iam_wildcard_violations(snippet) == ['Resource "*" com s3:GetObject']


def test_iam_wildcard_detector_allows_ssm_and_logs_exceptions() -> None:
    snippet = strip_comments(
        'data "aws_iam_policy_document" "x" {\n  statement {\n'
        '    actions   = ["ssm:GetParameter", "logs:CreateLogGroup"]\n    resources = ["*"]\n'
        "  }\n}\n"
    )
    assert iam_wildcard_violations(snippet) == []


def test_iam_wildcard_detector_flags_action_star() -> None:
    snippet = 'statement {\n  actions = ["*"]\n  resources = ["arn:x"]\n}\n'
    assert iam_wildcard_violations(snippet) == ["ação ampla demais: *"]


def test_iam_ssm_parameters_scoped_to_project() -> None:
    text = load_iac_files().get("iam.tf", "")
    assert "parameter/auto-channel/*" in text
    assert "AmazonSSMManagedInstanceCore" in text


def _instance_block() -> str:
    blocks = extract_blocks(
        load_iac_files().get("ec2.tf", ""), r'resource\s+"aws_instance"\s+"[^"]+"\s*\{'
    )
    assert len(blocks) == 1, "ec2.tf precisa declarar exatamente uma aws_instance"
    return blocks[0]


def test_ec2_runs_in_standard_cpu_mode_with_imdsv2() -> None:
    instance = _instance_block()
    assert re.search(r'\bcpu_credits\s*=\s*"standard"', instance)
    assert re.search(r'\bhttp_tokens\s*=\s*"required"', instance)
    assert re.search(r'\binstance_type\s*=\s*"t3\.micro"', instance)


def test_ec2_root_volume_is_gp3_encrypted_without_customer_key() -> None:
    instance = _instance_block()
    root = extract_blocks(instance, r"\broot_block_device\s*\{")
    assert len(root) == 1
    assert re.search(r'\bvolume_type\s*=\s*"gp3"', root[0])
    assert re.search(r"\bvolume_size\s*=\s*30\b", root[0])
    assert re.search(r"\bencrypted\s*=\s*true\b", root[0])
    assert "kms" not in root[0].lower()


def test_ec2_ssh_only_from_admin_cidr() -> None:
    text = load_iac_files().get("ec2.tf", "")
    ssh = extract_blocks(
        text, r'resource\s+"aws_vpc_security_group_ingress_rule"\s+"ssh_admin"\s*\{'
    )
    assert len(ssh) == 1
    assert re.search(r"\bcidr_ipv4\s*=\s*var\.admin_cidr\b", ssh[0])
    assert re.search(r"var\.admin_cidr\s*==\s*\"\"\s*\?\s*0\s*:\s*1", ssh[0])


def test_no_vpc_or_subnet_is_created() -> None:
    """Rede: VPC padrão. Criar VPC ou sub-rede traria NAT ou sub-rede privada por engano."""
    text = "\n".join(load_iac_files().values())
    assert not re.search(r'resource\s+"aws_(vpc|subnet|internet_gateway)"', text)


def test_s3_bucket_name_uses_account_id() -> None:
    assert re.search(
        r'bucket\s*=\s*"\$\{var\.project_name\}-\$\{data\.aws_caller_identity\.current\.account_id\}"',
        _s3_text(),
    )


def _block_of(text: str, header: str) -> str:
    blocks = extract_blocks(text, header)
    assert len(blocks) == 1, f"esperado um bloco para {header!r}, achei {len(blocks)}"
    return blocks[0]


def _lambda_function_block() -> str:
    text = load_iac_files().get("lambda.tf", "")
    return _block_of(text, r'resource\s+"aws_lambda_function"\s+"render"\s*\{')


def test_lambda_function_has_no_vpc_config_and_fixed_sizing() -> None:
    """Função de render fora de VPC (regra fixa) com 3 GB, 900 s e teto de concorrência."""
    function = _lambda_function_block()
    assert "vpc_config" not in function
    assert re.search(r'\bpackage_type\s*=\s*"Image"', function)
    assert re.search(r"\bmemory_size\s*=\s*3072\b", function)
    assert re.search(r"\btimeout\s*=\s*900\b", function)
    assert re.search(
        r"\breserved_concurrent_executions\s*=\s*var\.lambda_max_concurrency\b", function
    )
    assert re.search(r'\barchitectures\s*=\s*\["x86_64"\]', function)


def test_lambda_has_no_public_url_and_no_retries() -> None:
    text = load_iac_files().get("lambda.tf", "")
    assert "aws_lambda_function_url" not in text
    invoke = _block_of(
        text, r'resource\s+"aws_lambda_function_event_invoke_config"\s+"render"\s*\{'
    )
    assert re.search(r"\bmaximum_retry_attempts\s*=\s*0\b", invoke)


def test_lambda_secret_comes_from_ssm_decryption_not_literal() -> None:
    text = load_iac_files().get("lambda.tf", "")
    ssm = _block_of(text, r'data\s+"aws_ssm_parameter"\s+"lambda_callback_secret"\s*\{')
    assert re.search(r'\bname\s*=\s*"/auto-channel/lambda-callback-secret"', ssm)
    assert re.search(r"\bwith_decryption\s*=\s*true\b", ssm)
    assert "kms" not in ssm.lower()
    assert re.search(
        r"\bLAMBDA_CALLBACK_SECRET\s*=\s*data\.aws_ssm_parameter\.lambda_callback_secret\[0\]\.value",
        _lambda_function_block(),
    )


def test_lambda_role_has_only_log_permissions() -> None:
    """O papel da função só escreve logs: sem S3, sem SSM, sem EC2, sem wildcard."""
    text = load_iac_files().get("lambda_iam.tf", "")
    assert text, "lambda_iam.tf precisa existir"
    assert iam_wildcard_violations(text) == []
    actions = [
        action
        for statement in extract_blocks(text, r"\bstatement\s*\{")
        for action in _string_list(statement, "actions")
    ]
    # sts:AssumeRole é a política de confiança; as permissões do papel são só de log.
    permissions = sorted(a for a in actions if a != "sts:AssumeRole")
    assert permissions == ["logs:CreateLogStream", "logs:PutLogEvents"]


def test_lambda_log_group_keeps_logs_seven_days() -> None:
    text = load_iac_files().get("lambda_iam.tf", "")
    log_group = _block_of(text, r'resource\s+"aws_cloudwatch_log_group"\s+"render"\s*\{')
    assert re.search(r"\bretention_in_days\s*=\s*7\b", log_group)


def test_ec2_may_only_invoke_the_render_function() -> None:
    text = load_iac_files().get("iam.tf", "")
    assert "lambda:InvokeFunction" in text
    assert "function:${var.project_name}-render" in text
    assert "lambda:*" not in text


def test_ecr_repository_is_immutable_scanned_and_aes256() -> None:
    text = load_iac_files().get("ecr.tf", "")
    repo = _block_of(text, r'resource\s+"aws_ecr_repository"\s+"render"\s*\{')
    assert re.search(r'\bimage_tag_mutability\s*=\s*"IMMUTABLE"', repo)
    assert re.search(r"\bscan_on_push\s*=\s*true\b", repo)
    assert re.search(r"\bforce_delete\s*=\s*false\b", repo)
    assert re.search(r'\bencryption_type\s*=\s*"AES256"', repo)
    assert "kms" not in repo.lower()


def test_ecr_lifecycle_keeps_only_recent_images() -> None:
    text = load_iac_files().get("ecr.tf", "")
    assert re.search(r'\bcountType\s*=\s*"imageCountMoreThan"', text)
    assert re.search(r"\bcountNumber\s*=\s*3\b", text)


def test_litestream_backup_prefix_and_no_credentials() -> None:
    """Litestream grava em backup/ (sem expiração) e o YAML não leva credencial."""
    path = IAC_DIR.parent / "litestream" / "litestream.yml"
    text = path.read_text(encoding="utf-8")
    assert re.search(r"url:\s*s3://\$\{LITESTREAM_BUCKET\}/backup/autochannel\.db\s*$", text, re.M)
    assert re.search(r"^\s*-?\s*path:\s*/var/lib/autochannel/data/autochannel\.db\s*$", text, re.M)
    lowered = text.lower()
    for forbidden in ("access_key", "secret_key", "secret", "password", "token", "akia"):
        assert forbidden not in lowered, forbidden


def test_callback_secret_value_never_in_iac() -> None:
    """O .tf e o YAML não trazem valor de segredo nem chave de acesso AWS."""
    for name, text in load_iac_files().items():
        assert not re.search(r"\bAKIA[0-9A-Z]{16}\b|\bASIA[0-9A-Z]{16}\b", text), name
        assert 'variable "lambda_callback_secret"' not in text, name
    yml = (IAC_DIR.parent / "litestream" / "litestream.yml").read_text(encoding="utf-8")
    assert not re.search(r"\bAKIA[0-9A-Z]{16}\b", yml)


def test_no_kms_or_rds_in_new_files() -> None:
    for name in ("ecr.tf", "lambda.tf", "lambda_iam.tf"):
        text = load_iac_files().get(name, "")
        assert text, name
        assert "kms" not in text.lower(), name
        assert "rds" not in text.lower(), name
        assert "nat_gateway" not in text, name
