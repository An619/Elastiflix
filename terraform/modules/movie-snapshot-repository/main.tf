# Isolated candidate; never applied by the root module. It creates a NEW
# dedicated bucket and policies, but no roles, attachments or snapshot jobs.
data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  repository_prefix = "elastiflix/${var.environment}"
}

resource "aws_s3_bucket" "snapshots" {
  bucket = var.bucket_name
  tags   = var.tags
  lifecycle {
    # Protects only this Terraform bucket resource from destruction; does not
    # prevent API deletions, policy changes, data loss or account compromise.
    prevent_destroy = true
    precondition {
      condition     = data.aws_region.current.name == "us-east-2" && data.aws_caller_identity.current.account_id == var.expected_account_id
      error_message = "Snapshot bucket must be reviewed for the expected Ohio account."
    }
  }
}

resource "aws_s3_bucket_public_access_block" "snapshots" {
  bucket                  = aws_s3_bucket.snapshots.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "snapshots" {
  bucket = aws_s3_bucket.snapshots.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_versioning" "snapshots" {
  bucket = aws_s3_bucket.snapshots.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "snapshots" {
  bucket = aws_s3_bucket.snapshots.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

data "aws_iam_policy_document" "bucket" {
  statement {
    sid    = "DenyInsecureTransport"
    effect = "Deny"
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.snapshots.arn, "${aws_s3_bucket.snapshots.arn}/*"]
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "snapshots" {
  bucket = aws_s3_bucket.snapshots.id
  policy = data.aws_iam_policy_document.bucket.json
}

# Elastic's S3 repository needs delete and multipart permissions for normal
# operation. Do not attach writer policy to a restore cluster; only one cluster
# may write to a repository. Bucket-level list permissions may expose all names
# within this dedicated bucket, not just the prefix.
data "aws_iam_policy_document" "writer" {
  statement {
    actions   = ["s3:ListBucket", "s3:GetBucketLocation", "s3:ListBucketMultipartUploads", "s3:ListBucketVersions"]
    resources = [aws_s3_bucket.snapshots.arn]
  }
  statement {
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:AbortMultipartUpload", "s3:ListMultipartUploadParts"]
    resources = ["${aws_s3_bucket.snapshots.arn}/${local.repository_prefix}/*"]
  }
}

data "aws_iam_policy_document" "reader" {
  statement {
    actions   = ["s3:ListBucket", "s3:GetBucketLocation"]
    resources = [aws_s3_bucket.snapshots.arn]
  }
  statement {
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.snapshots.arn}/${local.repository_prefix}/*"]
  }
}

resource "aws_iam_policy" "writer" {
  name   = "${var.name_prefix}-${var.environment}-snapshot-writer"
  policy = data.aws_iam_policy_document.writer.json
  tags   = var.tags
}

resource "aws_iam_policy" "reader" {
  name   = "${var.name_prefix}-${var.environment}-snapshot-reader"
  policy = data.aws_iam_policy_document.reader.json
  tags   = var.tags
}
