# UNWIRED CANDIDATE: creates a new bucket and two new roles only if applied.
# No existing bucket, policy, state or IAM role is imported or modified here.
data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  primary_key     = "eks/staging/terraform.tfstate"
  recovery_prefix = "state-backups/eks-staging/"
  primary_arn     = "arn:aws:s3:::${var.primary_bucket_name}"
}

resource "aws_s3_bucket" "recovery" {
  bucket        = var.recovery_bucket_name
  force_destroy = false
  tags = {
    Project     = "Elastiflix"
    Environment = "staging"
    Purpose     = "terraform-state-recovery"
  }
  lifecycle {
    prevent_destroy = true
    precondition {
      condition     = data.aws_region.current.name == "us-east-2" && data.aws_caller_identity.current.account_id == var.expected_account_id
      error_message = "Recovery bucket must use the expected Ohio account."
    }
  }
}

resource "aws_s3_bucket_public_access_block" "recovery" {
  bucket                  = aws_s3_bucket.recovery.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "recovery" {
  bucket = aws_s3_bucket.recovery.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_versioning" "recovery" {
  bucket = aws_s3_bucket.recovery.id
  versioning_configuration {
    status = "Enabled"
  }
  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "recovery" {
  bucket = aws_s3_bucket.recovery.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

data "aws_iam_policy_document" "bucket" {
  statement {
    sid     = "DenyInsecureTransport"
    effect  = "Deny"
    actions = ["s3:*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    resources = [aws_s3_bucket.recovery.arn, "${aws_s3_bucket.recovery.arn}/*"]
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "recovery" {
  bucket = aws_s3_bucket.recovery.id
  policy = data.aws_iam_policy_document.bucket.json
}

locals {
  trusted_roles = {
    backup   = var.backup_trusted_role_arn
    recovery = var.recovery_trusted_role_arn
  }
}

data "aws_iam_policy_document" "trust" {
  for_each = local.trusted_roles
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "AWS"
      identifiers = [each.value]
    }
  }
}

resource "aws_iam_role" "worker" {
  for_each           = local.trusted_roles
  name               = "${var.role_name_prefix}-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.trust[each.key].json
  lifecycle {
    precondition {
      condition     = data.aws_region.current.name == "us-east-2" && data.aws_caller_identity.current.account_id == var.expected_account_id
      error_message = "Recovery roles must use the expected Ohio account."
    }
  }
}

data "aws_iam_policy_document" "backup" {
  statement {
    actions   = ["s3:GetObjectVersion"]
    resources = ["${local.primary_arn}/${local.primary_key}"]
  }
  statement {
    actions   = ["s3:PutObject", "s3:GetObjectVersion"]
    resources = ["${aws_s3_bucket.recovery.arn}/${local.recovery_prefix}*"]
  }
}

data "aws_iam_policy_document" "recovery" {
  statement {
    actions   = ["s3:ListBucketVersions"]
    resources = [aws_s3_bucket.recovery.arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["${local.recovery_prefix}*"]
    }
  }
  statement {
    actions   = ["s3:GetObjectVersion"]
    resources = ["${aws_s3_bucket.recovery.arn}/${local.recovery_prefix}*"]
  }
}

resource "aws_iam_role_policy" "backup" {
  name   = "versioned-state-backup"
  role   = aws_iam_role.worker["backup"].name
  policy = data.aws_iam_policy_document.backup.json
}

resource "aws_iam_role_policy" "recovery" {
  name   = "versioned-state-recovery-read-only"
  role   = aws_iam_role.worker["recovery"].name
  policy = data.aws_iam_policy_document.recovery.json
}
