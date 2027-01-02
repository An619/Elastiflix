# Isolated candidate; not called by the root module. Review the complete plan,
# lifecycle consequences, bucket/key ownership and costs before any use.
resource "aws_s3_bucket" "events" {
  bucket = var.bucket_name
  tags   = var.tags

  # Prevent Terraform from destroying the bucket; this does NOT protect its
  # objects from lifecycle expiration, API deletion, account loss or key loss.
  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_public_access_block" "events" {
  bucket                  = aws_s3_bucket.events.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "events" {
  bucket = aws_s3_bucket.events.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_versioning" "events" {
  bucket = aws_s3_bucket.events.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "events" {
  bucket = aws_s3_bucket.events.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = var.kms_key_arn
    }
    bucket_key_enabled = true
  }
}

# This lifecycle policy deletes archived event versions. Deploy only after the
# owner has reviewed retention semantics and approved the particular bucket.
# Marker objects live under a different prefix and are NOT expired here.
resource "aws_s3_bucket_lifecycle_configuration" "events" {
  bucket     = aws_s3_bucket.events.id
  depends_on = [aws_s3_bucket_versioning.events]

  rule {
    id     = "event-archive-expiration"
    status = "Enabled"
    filter {
      prefix = "search-events/v1/"
    }
    expiration {
      days = var.retention_days
    }
    noncurrent_version_expiration {
      noncurrent_days = var.retention_days
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}

# The TLS-only bucket policy is deliberately separate from application IAM and
# KMS policies; those must be designed and tested for the actual identities.
data "aws_iam_policy_document" "events" {
  # Writers must send both headers explicitly (including on multipart upload
  # initiation and copy). This fails closed rather than relying only on the
  # bucket default, which a writer can otherwise override.
  statement {
    sid    = "DenyUnexpectedEncryptionAlgorithm"
    effect = "Deny"
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.events.arn}/*"]
    condition {
      test     = "StringNotEquals"
      variable = "s3:x-amz-server-side-encryption"
      values   = ["aws:kms"]
    }
  }

  statement {
    sid    = "DenyUnexpectedKmsKey"
    effect = "Deny"
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.events.arn}/*"]
    condition {
      test     = "StringNotEquals"
      variable = "s3:x-amz-server-side-encryption-aws-kms-key-id"
      values   = [var.kms_key_arn]
    }
  }

  statement {
    sid    = "DenyInsecureTransport"
    effect = "Deny"
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.events.arn, "${aws_s3_bucket.events.arn}/*"]
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "events" {
  bucket = aws_s3_bucket.events.id
  policy = data.aws_iam_policy_document.events.json
}
