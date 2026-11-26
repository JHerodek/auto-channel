# Papel da função de render (IAM mínimo, F6-T04b). A função:
#   - NÃO acessa o S3: recebe URLs pré-assinadas no evento (o papel da EC2 é que assina);
#   - NÃO acessa o banco nem a EC2 (sem ec2:*) e NÃO lê o SSM em runtime: o segredo do
#     callback entra como variável de ambiente no deploy (lambda.tf);
#   - só escreve os próprios logs, no grupo criado aqui (retenção de 7 dias).

data "aws_iam_policy_document" "lambda_assume" {
  statement {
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

# Logs sem retenção custam para sempre: o grupo é criado pelo OpenTofu com 7 dias.
resource "aws_cloudwatch_log_group" "render" {
  name              = "/aws/lambda/${var.project_name}-render"
  retention_in_days = 7
}

data "aws_iam_policy_document" "lambda_logs" {
  statement {
    sid       = "WriteOwnLogStreams"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.render.arn}:*"]
  }
}

resource "aws_iam_role_policy" "lambda_logs" {
  name   = "render-logs"
  role   = aws_iam_role.lambda.id
  policy = data.aws_iam_policy_document.lambda_logs.json
}
