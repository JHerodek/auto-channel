# Variáveis da infraestrutura. Valores sensíveis NUNCA entram aqui nem em arquivo versionado:
# use variáveis de ambiente TF_VAR_* ou o Parameter Store (SSM).

variable "region" {
  type        = string
  description = "Região AWS onde a infraestrutura é criada."
  default     = "us-east-1"
}

variable "project_name" {
  type        = string
  description = "Prefixo dos nomes de recursos (bucket, instância, papéis)."
  default     = "auto-channel"
}

variable "admin_cidr" {
  type        = string
  description = "Seu IP em CIDR para SSH (ou vazio para só SSM, sem porta 22)."
  default     = ""

  validation {
    condition     = var.admin_cidr == "" || can(cidrhost(var.admin_cidr, 0))
    error_message = "admin_cidr deve ser vazio ou um CIDR válido, por exemplo 203.0.113.7/32."
  }
}

variable "lambda_max_concurrency" {
  type        = number
  description = "Teto de execuções simultâneas da função de render (usado na F6-T04b)."
  default     = 5
}

variable "lambda_image_uri" {
  type        = string
  description = "Imagem do render no ECR com digest (@sha256:...). Vazio = fase 1 (só ECR e papéis); preencha para criar a função Lambda (fase 2)."
  default     = ""

  validation {
    condition     = var.lambda_image_uri == "" || can(regex("@sha256:[0-9a-f]{64}$", var.lambda_image_uri))
    error_message = "lambda_image_uri deve trazer o digest (@sha256:...), para a função usar uma imagem imutável."
  }
}
