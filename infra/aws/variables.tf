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

variable "public_domain" {
  type        = string
  description = "Domínio público do painel, só o nome (ex.: painel.exemplo.com ou 203-0-113-7.sslip.io). Obrigatório para o bootstrap."
  default     = ""

  validation {
    condition     = var.public_domain == "" || can(regex("^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$", var.public_domain))
    error_message = "public_domain deve ser só o nome do host, em minúsculas (sem https://, porta ou caminho)."
  }
}

# Binários do Caddy e do Litestream: URL oficial da release e SHA-256 publicado nela. O executor não
# confirma esses valores sozinho: o operador preenche depois de conferir a página da release (e registra a
# data). Vazios, o bootstrap para antes de instalar qualquer coisa.
variable "caddy_url" {
  type        = string
  description = "URL oficial do binário Linux amd64 do Caddy (release do projeto). Vazio = o bootstrap não instala o Caddy."
  default     = ""
}

variable "caddy_sha256" {
  type        = string
  description = "SHA-256 do arquivo de caddy_url, publicado na mesma release."
  default     = ""

  validation {
    condition     = var.caddy_sha256 == "" || can(regex("^[0-9a-f]{64}$", var.caddy_sha256))
    error_message = "caddy_sha256 deve ter 64 caracteres hexadecimais minúsculos."
  }
}

variable "litestream_url" {
  type        = string
  description = "URL oficial do binário Linux amd64 do Litestream (release do projeto). Vazio = o bootstrap não instala o Litestream."
  default     = ""
}

variable "litestream_sha256" {
  type        = string
  description = "SHA-256 do arquivo de litestream_url, publicado na mesma release."
  default     = ""

  validation {
    condition     = var.litestream_sha256 == "" || can(regex("^[0-9a-f]{64}$", var.litestream_sha256))
    error_message = "litestream_sha256 deve ter 64 caracteres hexadecimais minúsculos."
  }
}

variable "monthly_budget_usd" {
  type        = number
  description = "Orçamento mensal em US$ para o alarme de custo (budget.tf)."
  default     = 10
}

variable "alert_email" {
  type        = string
  description = "E-mail que recebe os alertas de orçamento. Sem padrão: informe-o com TF_VAR_alert_email."

  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.alert_email))
    error_message = "alert_email deve ser um endereço de e-mail válido."
  }
}
