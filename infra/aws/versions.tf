# Auto-Channel, F6 (opcional): infraestrutura AWS com OpenTofu.
#
# ESTADO: backend LOCAL (sem S3 nem DynamoDB para o estado: custo zero e simples).
# O arquivo `terraform.tfstate` fica NA PASTA infra/aws/ e está FORA do git (.gitignore).
# Ele é necessário para alterar ou destruir a infraestrutura: copie-o para um lugar
# seguro (fora da AWS e fora do repositório) logo após cada `tofu apply`.
#
# Regras fixas (ARQUITETURA §2.4, testadas em backend/tests/unit/infra):
# sem RDS, sem NAT Gateway, sem KMS com chave do cliente e sem vpc_config.

terraform {
  required_version = ">= 1.8"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region = var.region
}
