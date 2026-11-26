output "bucket_name" {
  description = "Bucket S3 da área de troca (render/) e do backup (backup/)"
  value       = aws_s3_bucket.storage.id
}

output "public_ip" {
  description = "IP elástico do painel (aponte o domínio ou o sslip.io para ele)"
  value       = aws_eip.panel.public_ip
}

output "instance_id" {
  description = "ID da instância EC2 (para o Session Manager)"
  value       = aws_instance.panel.id
}

output "instance_role_arn" {
  description = "ARN do papel da instância"
  value       = aws_iam_role.ec2.arn
}
