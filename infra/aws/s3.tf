# Bucket de TRANSFERÊNCIA (área de troca e backup), não o storage principal.
#   - render/  : insumos e saídas dos agentes e do Lambda; expira em 1 dia.
#   - backup/  : réplica do SQLite pelo Litestream (F6-T04b); sem expiração.
# O storage principal fica no EBS da instância (ver o topo da F6-1 no plano).
# Lifecycle espelha lifecycle_rules() de backend/src/autochannel/storage/lifecycle.py.
# Criptografia SSE-S3 (AES256): sem CMK, sem kms_key_id.

data "aws_caller_identity" "current" {}

resource "aws_s3_bucket" "transfer" {
  bucket = "${var.project_name}-${data.aws_caller_identity.current.account_id}"

  # Desligado de propósito: um bucket com dados não é apagado por engano pelo destroy.
  # Para destruir, esvazie-o antes (ver infra/aws/README.md).
  force_destroy = false
}

# Versionamento: uma réplica do Litestream sobrescrita ou apagada (ex.: instância comprometida)
# fica recuperável por um tempo. As versões antigas de backup/ expiram (abaixo) para não crescer.
resource "aws_s3_bucket_versioning" "transfer" {
  bucket = aws_s3_bucket.transfer.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_public_access_block" "transfer" {
  bucket = aws_s3_bucket.transfer.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "transfer" {
  bucket = aws_s3_bucket.transfer.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "transfer" {
  bucket = aws_s3_bucket.transfer.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "transfer" {
  bucket = aws_s3_bucket.transfer.id

  # Regra 1: render-1d (prefixo render/ expira em 1 dia).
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

  # Regra 2: ephemeral-1d (objetos com tag retention=ephemeral em render/ expiram em 1 dia).
  rule {
    id     = "ephemeral-1d"
    status = "Enabled"

    filter {
      and {
        prefix = "render/"
        tags = {
          retention = "ephemeral"
        }
      }
    }

    expiration {
      days = 1
    }
  }

  # Regra 2b: versões antigas de backup/ expiram em 7 dias (a versão atual nunca expira).
  rule {
    id     = "backup-noncurrent-7d"
    status = "Enabled"

    filter {
      prefix = "backup/"
    }

    noncurrent_version_expiration {
      noncurrent_days = 7
    }
  }

  # Regra 3: abort-multipart (aborta upload multipart incompleto após 1 dia, em todo o bucket).
  rule {
    id     = "abort-multipart"
    status = "Enabled"

    filter {}

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

# Recusa qualquer requisição sem TLS (aws:SecureTransport = false).
data "aws_iam_policy_document" "transfer_tls_only" {
  statement {
    sid     = "DenyInsecureTransport"
    effect  = "Deny"
    actions = ["s3:*"]

    resources = [
      aws_s3_bucket.transfer.arn,
      "${aws_s3_bucket.transfer.arn}/*",
    ]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "transfer" {
  bucket = aws_s3_bucket.transfer.id
  policy = data.aws_iam_policy_document.transfer_tls_only.json

  depends_on = [aws_s3_bucket_public_access_block.transfer]
}
