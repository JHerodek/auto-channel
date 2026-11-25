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
