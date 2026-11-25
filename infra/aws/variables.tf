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
