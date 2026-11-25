# Instância do painel (perfil hybrid), t3.micro em modo CPU "standard" (sem créditos ilimitados).
# Rede: VPC PADRÃO e sub-rede pública. Sem NAT Gateway, sem sub-rede privada, sem VPC própria.
# Disco raiz gp3 criptografado com a chave gerenciada pela AWS (sem kms_key_id).

data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

data "aws_ami" "al2023" {
  most_recent = true
  owners      = ["amazon"]

  filter {
    name   = "name"
    values = ["al2023-ami-2023.*-x86_64"]
  }

  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }
}

resource "aws_security_group" "app" {
  name        = "${var.project_name}-app"
  description = "HTTP/HTTPS publicos (Caddy/ACME) e SSH so do administrador"
  vpc_id      = data.aws_vpc.default.id
}

resource "aws_vpc_security_group_ingress_rule" "http" {
  security_group_id = aws_security_group.app.id
  description       = "HTTP (ACME e redirecionamento)"
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_ingress_rule" "https" {
  security_group_id = aws_security_group.app.id
  description       = "HTTPS (painel)"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = "0.0.0.0/0"
}

# SSH só para o IP do administrador; sem var.admin_cidr, nenhuma regra (use Session Manager).
resource "aws_vpc_security_group_ingress_rule" "ssh_admin" {
  count = var.admin_cidr == "" ? 0 : 1

  security_group_id = aws_security_group.app.id
  description       = "SSH somente do administrador"
  ip_protocol       = "tcp"
  from_port         = 22
  to_port           = 22
  cidr_ipv4         = var.admin_cidr
}

resource "aws_vpc_security_group_egress_rule" "all_out" {
  security_group_id = aws_security_group.app.id
  description       = "Saida liberada (APIs externas, S3, SSM)"
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_instance" "app" {
  ami                    = data.aws_ami.al2023.id
  instance_type          = "t3.micro"
  subnet_id              = sort(data.aws_subnets.default.ids)[0]
  vpc_security_group_ids = [aws_security_group.app.id]
  iam_instance_profile   = aws_iam_instance_profile.ec2.name

  # Modo standard: sem créditos ilimitados (cobrança extra de CPU).
  credit_specification {
    cpu_credits = "standard"
  }

  # IMDSv2 obrigatório.
  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required"
  }

  root_block_device {
    volume_type           = "gp3"
    volume_size           = 30
    encrypted             = true
    delete_on_termination = true
  }

  # Mínimo: swap de 2 GB e atualização do sistema. O restante (Caddy, Litestream, app)
  # entra no bootstrap da F6-T05.
  user_data = <<-EOT
    #!/bin/bash
    set -euo pipefail
    dnf update -y
    if [ ! -f /swapfile ]; then
      fallocate -l 2G /swapfile
      chmod 600 /swapfile
      mkswap /swapfile
    fi
    swapon /swapfile 2>/dev/null || true
    grep -q '^/swapfile ' /etc/fstab || echo '/swapfile swap swap defaults 0 0' >> /etc/fstab
  EOT

  tags = {
    Name = "${var.project_name}-app"
  }
}

# IPv4 fixo (Elastic IP na VPC). Parado, cobra; o destroy precisa dele removido (guia F6-T06).
resource "aws_eip" "app" {
  domain   = "vpc"
  instance = aws_instance.app.id

  tags = {
    Name = "${var.project_name}-app"
  }
}
