# Repositório da imagem do render Lambda (contrato em F6-T03a). Free Tier do ECR: 500 MB.

resource "aws_ecr_repository" "lambda_render" {
  name                 = "${var.project_name}-lambda-render"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = false

  image_scanning_configuration {
    scan_on_push = true
  }
}

# Mantém só as 3 últimas imagens.
resource "aws_ecr_lifecycle_policy" "lambda_render" {
  repository = aws_ecr_repository.lambda_render.name

  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Manter so as 3 ultimas imagens"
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

output "ecr_repository_url" {
  description = "URL do repositório ECR (para o docker push feito pelo usuário)"
  value       = aws_ecr_repository.lambda_render.repository_url
}
