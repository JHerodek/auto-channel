# Painel (perfil hybrid): EC2 t3.micro em modo standard, SQLite no EBS.
# Rede: VPC padrão e sub-rede pública (sem NAT, sem VPC própria, sem sub-rede privada).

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
    values = ["al2023-ami-*-x86_64"]
  }
}

resource "aws_security_group" "panel" {
  name        = "${var.project_name}-panel"
  description = "Painel Auto-Channel: HTTPS publico, SSH so para o admin"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description = "HTTP (ACME e redirecionamento do Caddy)"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  ingress {
    description = "HTTPS (painel)"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  dynamic "ingress" {
    for_each = var.admin_cidr == "" ? [] : [var.admin_cidr]
    content {
      description = "SSH do admin (opcional)"
      from_port   = 22
      to_port     = 22
      protocol    = "tcp"
      cidr_blocks = [ingress.value]
    }
  }

  egress {
    description = "Saida liberada (APIs externas, SSM, S3)"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_instance" "panel" {
  ami                    = data.aws_ami.al2023.id
  instance_type          = "t3.micro"
  subnet_id              = data.aws_subnets.default.ids[0]
  vpc_security_group_ids = [aws_security_group.panel.id]
  iam_instance_profile   = aws_iam_instance_profile.ec2.name

  # Modo standard: sem créditos ilimitados (que cobram por vCPU-hora extra).
  credit_specification {
    cpu_credits = "standard"
  }

  metadata_options {
    http_tokens = "required" # IMDSv2
  }

  root_block_device {
    volume_type = "gp3"
    volume_size = 30
    encrypted   = true # chave gerenciada pela AWS; sem kms_key_id
  }

  user_data = templatefile("${path.module}/files/bootstrap.sh", {
    project_name       = var.project_name
    bucket_name        = aws_s3_bucket.storage.id
    region             = var.region
    ac_domain          = var.ac_domain
    caddy_version      = var.caddy_version
    caddy_sha256       = var.caddy_sha256
    litestream_version = var.litestream_version
    litestream_sha256  = var.litestream_sha256
    caddyfile          = file("${path.module}/../hybrid/Caddyfile")
    service_unit       = file("${path.module}/../hybrid/autochannel.service")
    litestream_config  = file("${path.module}/files/litestream.yml")
    litestream_unit    = file("${path.module}/files/litestream.service")
  })
  user_data_replace_on_change = false

  tags = {
    Name = "${var.project_name}-panel"
  }
}

resource "aws_eip" "panel" {
  domain   = "vpc"
  instance = aws_instance.panel.id

  tags = {
    Name = "${var.project_name}-panel"
  }
}
