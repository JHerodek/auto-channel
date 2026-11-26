# Repositório da imagem de render por segmento (infra/lambda-render/Dockerfile), F6-T04b.
# Tags IMUTÁVEIS: a função aponta para um digest (@sha256:...) e nenhuma tag é reescrita.
# Criptografia AES256 (SSE do próprio ECR), sem KMS com chave do cliente.

resource "aws_ecr_repository" "render" {
  name                 = "${var.project_name}-render"
  image_tag_mutability = "IMMUTABLE"

  # Desligado de propósito: apagar o repositório com imagens exige esvaziá-lo antes.
  force_delete = false

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "AES256"
  }
}

# Mantém só as 3 imagens mais recentes (Free Tier do ECR: 500 MB).
resource "aws_ecr_lifecycle_policy" "render" {
  repository = aws_ecr_repository.render.name

  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Mantem as 3 imagens mais recentes"
        selection = {
          tagStatus   = "any"
          countType   = "imageCountMoreThan"
          countNumber = 3
        }
        action = {
          type = "expire"
        }
      },
    ]
  })
}
