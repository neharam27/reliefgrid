terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

variable "bucket_name" {
  type = string
}

variable "force_destroy" {
  description = "Lets `terraform destroy` empty the bucket. True for dev, false for anything that matters."
  type        = bool
  default     = false
}

variable "expire_after_days" {
  description = "Photos of a flood task are of no use for ever."
  type        = number
  default     = 90
}

resource "aws_s3_bucket" "photos" {
  #checkov:skip=CKV2_AWS_62: No consumer wants bucket events.
  #checkov:skip=CKV_AWS_144: One region on purpose: the project is torn down after a demo and a replica doubles the bill.
  #checkov:skip=CKV_AWS_145: S3-managed keys encrypt it. A customer key costs 1 USD a month and, once destroyed, locks the data away.
  #checkov:skip=CKV_AWS_18: Access logs need a second bucket to hold them and nobody reads them here; turn on for prod with CloudTrail data events.
  bucket        = var.bucket_name
  force_destroy = var.force_destroy
}

resource "aws_s3_bucket_public_access_block" "photos" {
  bucket                  = aws_s3_bucket.photos.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "photos" {
  bucket = aws_s3_bucket.photos.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_versioning" "photos" {
  bucket = aws_s3_bucket.photos.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "photos" {
  bucket = aws_s3_bucket.photos.id

  rule {
    id     = "expire"
    status = "Enabled"
    filter {}
    expiration {
      days = var.expire_after_days
    }
    noncurrent_version_expiration {
      noncurrent_days = 7
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }

  depends_on = [aws_s3_bucket_versioning.photos]
}

data "aws_iam_policy_document" "tls_only" {
  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.photos.arn, "${aws_s3_bucket.photos.arn}/*"]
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

resource "aws_s3_bucket_policy" "photos" {
  bucket = aws_s3_bucket.photos.id
  policy = data.aws_iam_policy_document.tls_only.json
}

output "bucket" {
  value = aws_s3_bucket.photos.id
}

output "bucket_arn" {
  value = aws_s3_bucket.photos.arn
}
