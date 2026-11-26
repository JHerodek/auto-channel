# Papel do Lambda de render: SEM acesso ao S3 (URLs pré-assinadas), SEM banco, SEM EC2.
# Sem vpc_config: a função fica fora de VPC (regra fixa, sem NAT).

data "aws_iam_policy_document" "lambda_assume" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "lambda" {
  name               = "${var.project_name}-render-lambda"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy_attachment" "lambda_logs" {
  role       = aws_iam_role.lambda.name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

# Só o segredo do callback. Nada além disso.
resource "aws_iam_role_policy" "lambda_callback_secret" {
  name = "read-callback-secret"
  role = aws_iam_role.lambda.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ReadCallbackSecret"
        Effect   = "Allow"
        Action   = ["ssm:GetParameter"]
        Resource = "arn:${data.aws_partition.current.partition}:ssm:${var.region}:${data.aws_caller_identity.current.account_id}:parameter/auto-channel/lambda-callback-secret"
      },
    ]
  })
}

# Grupo de logs com retenção de 7 dias (sem retenção, o custo cresce para sempre).
resource "aws_cloudwatch_log_group" "lambda_render" {
  name              = "/aws/lambda/${var.project_name}-render"
  retention_in_days = 7
}
