# Render por segmento no Lambda (container, fora de VPC). Duas fases:
# 1) apply sem lambda_image_uri (count = 0) para criar o ECR;
# 2) docker push da imagem (ação do usuário) e apply com lambda_image_uri=<url>@sha256:...
# Ver infra/aws/README.md.

variable "lambda_image_uri" {
  type        = string
  description = "URI da imagem no ECR, com digest (<repo>@sha256:...). Vazio = Lambda não criado ainda."
  default     = ""
}

resource "aws_lambda_function" "render" {
  count = var.lambda_image_uri == "" ? 0 : 1

  function_name = "${var.project_name}-render"
  package_type  = "Image"
  image_uri     = var.lambda_image_uri
  role          = aws_iam_role.lambda.arn
  architectures = ["x86_64"]

  memory_size = 3072 # 3 GB (ARQUITETURA §4.4 item 9)
  timeout     = 300

  # Teto de concorrência. Se a cota da conta recusar, reduza lambda_max_concurrency (README).
  reserved_concurrent_executions = var.lambda_max_concurrency

  ephemeral_storage {
    size = 2048
  }

  environment {
    variables = {
      MAX_OUTPUT_MB = "200"
    }
  }

  # SEM vpc_config: a função fica fora de VPC (regra fixa, sem NAT Gateway).

  depends_on = [aws_cloudwatch_log_group.lambda_render, aws_iam_role_policy_attachment.lambda_logs]
}

# Sem URL pública da função (aws_lambda_function_url). A instância só invoca por ARN.
locals {
  lambda_render_arn = "arn:${data.aws_partition.current.partition}:lambda:${var.region}:${data.aws_caller_identity.current.account_id}:function:${var.project_name}-render"
}

resource "aws_iam_role_policy" "ec2_invoke_render" {
  name = "invoke-render-lambda"
  role = aws_iam_role.ec2.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "InvokeRenderOnly"
        Effect   = "Allow"
        Action   = ["lambda:InvokeFunction"]
        Resource = local.lambda_render_arn
      },
    ]
  })
}
