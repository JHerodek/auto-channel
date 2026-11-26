# Auto-Channel, infraestrutura opcional da F6 (ARQUITETURA §2.4 e §8.3).
#
# Estado: backend LOCAL (sem bucket de estado). O arquivo terraform.tfstate
# fica fora do git (ver .gitignore) e deve ser COPIADO pelo usuário para um
# lugar seguro: sem ele não há como destruir a infraestrutura.
#
# Ferramenta: OpenTofu (tofu). Provedor: hashicorp/aws, major 6 (conferida em 24/11/2026).
# Ao atualizar a major, leia o guia de upgrade do provedor antes.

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
