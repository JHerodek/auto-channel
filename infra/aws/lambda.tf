# Função de render por segmento (F6-T04b). Duas fases, porque a função precisa de uma imagem já
# enviada ao ECR: com var.lambda_image_uri vazia, nada é criado aqui (count = 0).
#
# Regras fixas: SEM vpc_config (fora de VPC, sem NAT), sem URL pública (só a EC2 invoca, iam.tf),
# sem nova tentativa automática (o erro volta pelo callback assinado; repetir cobraria de novo).

# Segredo do callback (HMAC): SSM SecureString criado à parte (ver README, Ação do usuário).
# A chave é a gerenciada pela AWS (sem CMK). O valor vai para a variável de ambiente da função
# e nunca para o código, para o banco ou para a API.
data "aws_ssm_parameter" "lambda_callback_secret" {
  count           = var.lambda_image_uri == "" ? 0 : 1
  name            = "/auto-channel/lambda-callback-secret"
  with_decryption = true
}

resource "aws_lambda_function" "render" {
  count = var.lambda_image_uri == "" ? 0 : 1

  function_name = "${var.project_name}-render"
  package_type  = "Image"
  image_uri     = var.lambda_image_uri
  role          = aws_iam_role.lambda.arn
  architectures = ["x86_64"]

  # 3 GB de RAM (ARQUITETURA §4.4 item 9) e teto de 900 s, o máximo do Lambda.
  memory_size = 3072
  timeout     = 900

  # Teto de execuções simultâneas: cabe na cota da conta (ver README se o apply reclamar).
  reserved_concurrent_executions = var.lambda_max_concurrency

  ephemeral_storage {
    size = 2048
  }

  environment {
    variables = {
      LAMBDA_CALLBACK_SECRET = data.aws_ssm_parameter.lambda_callback_secret[0].value
    }
  }

  depends_on = [
    aws_cloudwatch_log_group.render,
    aws_iam_role_policy.lambda_logs,
  ]
}

# Invocação assíncrona sem novas tentativas: o Lambda não repete o que já foi despachado.
resource "aws_lambda_function_event_invoke_config" "render" {
  count = var.lambda_image_uri == "" ? 0 : 1

  function_name          = aws_lambda_function.render[0].function_name
  maximum_retry_attempts = 0
}
