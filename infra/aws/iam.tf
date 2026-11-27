# Papel da instância EC2 (IAM mínimo). Cada permissão de dados tem Resource explícito;
# nunca "*" em ação de dados. Não cria chave de acesso de usuário IAM.

data "aws_partition" "current" {}

data "aws_region" "current" {}

data "aws_iam_policy_document" "ec2_assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "ec2" {
  name               = "${var.project_name}-ec2"
  assume_role_policy = data.aws_iam_policy_document.ec2_assume.json
}

# 1. S3: objetos só em render/ e backup/ (o bucket não tem projects/*).
data "aws_iam_policy_document" "ec2_s3_objects" {
  statement {
    sid = "TransferObjects"
    actions = [
      "s3:GetObject",
      "s3:PutObject",
      "s3:DeleteObject",
      "s3:PutObjectTagging",
    ]

    resources = [
      "${aws_s3_bucket.transfer.arn}/render/*",
      "${aws_s3_bucket.transfer.arn}/backup/*",
    ]
  }

  statement {
    sid       = "ListTransferPrefixes"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.transfer.arn]

    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["render/*", "backup/*"]
    }
  }
}

resource "aws_iam_role_policy" "ec2_s3" {
  name   = "transfer-bucket"
  role   = aws_iam_role.ec2.id
  policy = data.aws_iam_policy_document.ec2_s3_objects.json
}

# 2. SSM Parameter Store: só os parâmetros do projeto (KEK e segredos de infra).
data "aws_iam_policy_document" "ec2_ssm_parameters" {
  statement {
    sid     = "ReadProjectParameters"
    actions = ["ssm:GetParameter"]

    resources = [
      "arn:${data.aws_partition.current.partition}:ssm:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:parameter/auto-channel/*",
    ]
  }
}

resource "aws_iam_role_policy" "ec2_ssm_parameters" {
  name   = "project-parameters"
  role   = aws_iam_role.ec2.id
  policy = data.aws_iam_policy_document.ec2_ssm_parameters.json
}

# 3. Acesso por Session Manager (sem abrir a porta 22).
resource "aws_iam_role_policy_attachment" "ec2_ssm_core" {
  role       = aws_iam_role.ec2.name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

# A política gerenciada acima pode ler parâmetros SSM com Resource "*"; esta negação limita a leitura
# de parâmetros ao prefixo do projeto (Deny prevalece sobre qualquer Allow).
data "aws_iam_policy_document" "ec2_ssm_deny_other_params" {
  statement {
    sid       = "DenyParamsOutsideProject"
    effect    = "Deny"
    actions   = ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"]
    resources = ["*"]
    not_resources = [
      "arn:${data.aws_partition.current.partition}:ssm:${var.region}:${data.aws_caller_identity.current.account_id}:parameter/auto-channel/*",
    ]
  }
}

resource "aws_iam_role_policy" "ec2_ssm_deny_other_params" {
  name   = "deny-ssm-parameters-outside-project"
  role   = aws_iam_role.ec2.name
  policy = data.aws_iam_policy_document.ec2_ssm_deny_other_params.json
}

resource "aws_iam_instance_profile" "ec2" {
  name = "${var.project_name}-ec2"
  role = aws_iam_role.ec2.name
}

# 4. Disparo da função de render (F6-T04b): só esta função, só invocação. Sem URL pública.
data "aws_iam_policy_document" "ec2_lambda_invoke" {
  statement {
    sid     = "InvokeRenderFunction"
    actions = ["lambda:InvokeFunction"]

    resources = [
      "arn:${data.aws_partition.current.partition}:lambda:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:function:${var.project_name}-render",
    ]
  }
}

resource "aws_iam_role_policy" "ec2_lambda_invoke" {
  name   = "invoke-render"
  role   = aws_iam_role.ec2.id
  policy = data.aws_iam_policy_document.ec2_lambda_invoke.json
}
