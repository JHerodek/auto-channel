output "bucket_name" {
  description = "Nome do bucket de transferência (render/ e backup/)."
  value       = aws_s3_bucket.transfer.bucket
}

output "public_ip" {
  description = "IPv4 fixo (Elastic IP) do painel. Aponte o domínio para ele."
  value       = aws_eip.app.public_ip
}

output "instance_id" {
  description = "ID da instância EC2 (para o Session Manager)."
  value       = aws_instance.app.id
}

output "instance_role_arn" {
  description = "ARN do papel IAM da instância (permissões mínimas)."
  value       = aws_iam_role.ec2.arn
}

output "ecr_repository_url" {
  description = "URL do repositório ECR da imagem de render (para o docker push da F6-T04b)."
  value       = aws_ecr_repository.render.repository_url
}

output "lambda_function_name" {
  description = "Nome da função de render (vazio enquanto lambda_image_uri estiver vazia)."
  value       = one(aws_lambda_function.render[*].function_name)
}
