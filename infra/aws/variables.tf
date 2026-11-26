variable "region" {
  type    = string
  default = "us-east-1"
}

variable "project_name" {
  type    = string
  default = "auto-channel"
}

variable "admin_cidr" {
  type        = string
  description = "Seu IP em CIDR para SSH (ou vazio para só SSM)"
  default     = ""
}

variable "lambda_max_concurrency" {
  type        = number
  description = "Teto de execuções simultâneas do Lambda de render (cabe na cota da conta)"
  default     = 5
}

variable "ac_domain" {
  type        = string
  description = "Domínio do painel (ex.: painel.exemplo.com) ou <IP>.sslip.io. Vazio bloqueia o bootstrap até o usuário informar."
  default     = ""
}

variable "caddy_version" {
  type        = string
  description = "Versão do Caddy (sem o v). Confirmada na página oficial de release."
  default     = "2.11.9"
}

variable "caddy_sha256" {
  type        = string
  description = "SHA-256 do tar.gz linux amd64 do Caddy, copiado do checksums oficial. Vazio bloqueia o bootstrap."
  default     = "" # TODO(F6-T05): confirmar o hash na página oficial de release do Caddy
}

variable "litestream_version" {
  type        = string
  description = "Versão do Litestream (sem o v). Confirmada na página oficial de release."
  default     = "0.5.18"
}

variable "litestream_sha256" {
  type        = string
  description = "SHA-256 do tar.gz linux amd64 do Litestream, copiado do checksums oficial. Vazio bloqueia o bootstrap."
  default     = "" # TODO(F6-T05): confirmar o hash na página oficial de release do Litestream
}
