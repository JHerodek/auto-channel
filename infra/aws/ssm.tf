# Segredo do callback HMAC do Lambda (ARQUITETURA §2.4 e F6-T03b).
# O valor NÃO fica em arquivo: o usuário gera e passa por TF_VAR_lambda_callback_secret.
# Gerar: python -c "import secrets; print(secrets.token_urlsafe(48))"
# Padrão SecureString com a chave gerenciada pela AWS (nunca CMK). Parâmetros standard são gratuitos.

variable "lambda_callback_secret" {
  type        = string
  description = "Segredo HMAC do callback do Lambda. Passe por TF_VAR_lambda_callback_secret, nunca em arquivo."
  sensitive   = true
  default     = ""
}

resource "aws_ssm_parameter" "lambda_callback_secret" {
  # Só cria com o valor informado: o SSM recusa valor vazio.
  count = var.lambda_callback_secret == "" ? 0 : 1

  name  = "/auto-channel/lambda-callback-secret"
  type  = "SecureString"
  value = var.lambda_callback_secret

  lifecycle {
    ignore_changes = [value]
  }
}
