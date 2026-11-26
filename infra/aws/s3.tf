# Área de troca com os agentes e o Lambda (prefixo render/) e backup do SQLite (prefixo backup/).
# O storage principal de mídia fica no EBS (local). O bucket NÃO guarda arquivos finais.
# As regras de lifecycle espelham lifecycle_rules() (backend/src/autochannel/storage/lifecycle.py);
# o teste backend/tests/unit/infra/test_iac_rules.py compara os dois.

data "aws_caller_identity" "current" {}

resource "aws_s3_bucket" "storage" {
  bucket = "${var.project_name}-${data.aws_caller_identity.current.account_id}"

  # Desligado de propósito: o destroy só remove bucket vazio (ver docs/guias/implantacao-aws.md).
  force_destroy = false
}

resource "aws_s3_bucket_public_access_block" "storage" {
  bucket                  = aws_s3_bucket.storage.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "storage" {
  bucket = aws_s3_bucket.storage.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

# SSE-S3 (AES256), gerenciada pela AWS. Nunca aws:kms com chave do cliente.
resource "aws_s3_bucket_server_side_encryption_configuration" "storage" {
  bucket = aws_s3_bucket.storage.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "storage" {
  bucket = aws_s3_bucket.storage.id

  depends_on = [aws_s3_bucket_ownership_controls.storage]

  rule {
    id     = "render-1d"
    status = "Enabled"

    filter {
      prefix = "render/"
    }

    expiration {
      days = 1
    }
  }

  rule {
    id     = "ephemeral-1d"
    status = "Enabled"

    filter {
      tag {
        key   = "retention"
        value = "ephemeral"
      }
    }

    expiration {
      days = 1
    }
  }

  rule {
    id     = "abort-multipart"
    status = "Enabled"

    filter {}

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

# Recusa qualquer tráfego sem TLS.
resource "aws_s3_bucket_policy" "storage" {
  bucket = aws_s3_bucket.storage.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "DenyInsecureTransport"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource = [
          aws_s3_bucket.storage.arn,
          "${aws_s3_bucket.storage.arn}/*",
        ]
        Condition = {
          Bool = { "aws:SecureTransport" = "false" }
        }
      },
    ]
  })

  depends_on = [aws_s3_bucket_public_access_block.storage]
}
