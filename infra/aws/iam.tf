# Papel da instância EC2. Sem chaves de acesso de usuário IAM: o app usa o papel.
# Nada de Action/Resource "*" em ação de dados (o teste de regras fixas recusa).

data "aws_partition" "current" {}

locals {
  partition = data.aws_partition.current.partition
  account   = data.aws_caller_identity.current.account_id
}

data "aws_iam_policy_document" "ec2_assume" {
  statement {
    effect  = "Allow"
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

# 1) S3: só a área de troca (render/) e o backup do Litestream (backup/).
resource "aws_iam_role_policy" "ec2_s3" {
  name = "s3-render-and-backup"
  role = aws_iam_role.ec2.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "ObjectsRenderAndBackup"
        Effect = "Allow"
        Action = [
          "s3:GetObject",
          "s3:PutObject",
          "s3:DeleteObject",
          "s3:PutObjectTagging",
        ]
        Resource = [
          "${aws_s3_bucket.storage.arn}/render/*",
          "${aws_s3_bucket.storage.arn}/backup/*",
        ]
      },
      {
        Sid      = "ListPrefixesOnly"
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = aws_s3_bucket.storage.arn
        Condition = {
          StringLike = { "s3:prefix" = ["render/*", "backup/*"] }
        }
      },
    ]
  })
}

# 2) SSM Parameter Store: KEK e segredos de infra (parâmetros standard, chave gerenciada pela AWS).
resource "aws_iam_role_policy" "ec2_ssm_params" {
  name = "ssm-auto-channel-params"
  role = aws_iam_role.ec2.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ReadInfraParameters"
        Effect   = "Allow"
        Action   = ["ssm:GetParameter"]
        Resource = "arn:${local.partition}:ssm:${var.region}:${local.account}:parameter/auto-channel/*"
      },
    ]
  })
}

# 3) Acesso por Session Manager (sem porta 22 aberta).
resource "aws_iam_role_policy_attachment" "ec2_ssm_core" {
  role       = aws_iam_role.ec2.name
  policy_arn = "arn:${local.partition}:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "ec2" {
  name = "${var.project_name}-ec2"
  role = aws_iam_role.ec2.name
}
