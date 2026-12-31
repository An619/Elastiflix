# Unwired candidate. This module creates a new IAM role and attaches exactly
# one supplied policy only when a separately reviewed caller applies it.
data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  issuer_hostpath = trimprefix(var.oidc_issuer_url, "https://")
}

data "aws_iam_policy_document" "assume" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [var.oidc_provider_arn]
    }
    condition {
      test     = "StringEquals"
      variable = "${local.issuer_hostpath}:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "${local.issuer_hostpath}:sub"
      values   = ["system:serviceaccount:${var.namespace}:${var.service_account}"]
    }
  }
}

resource "aws_iam_role" "snapshot" {
  name               = var.role_name
  assume_role_policy = data.aws_iam_policy_document.assume.json
  tags               = var.tags
  lifecycle {
    precondition {
      condition     = data.aws_region.current.name == "us-east-2" && data.aws_caller_identity.current.account_id == var.expected_account_id
      error_message = "Snapshot identity must target the expected Ohio account."
    }
    precondition {
      condition     = var.oidc_provider_arn == "arn:aws:iam::${var.expected_account_id}:oidc-provider/${local.issuer_hostpath}"
      error_message = "OIDC provider ARN must match the exact reviewed account and issuer."
    }
    precondition {
      condition     = startswith(var.snapshot_policy_arn, "arn:aws:iam::${var.expected_account_id}:policy/")
      error_message = "Snapshot policy must be account-owned and reviewed."
    }
  }
}

resource "aws_iam_role_policy_attachment" "snapshot" {
  role       = aws_iam_role.snapshot.name
  policy_arn = var.snapshot_policy_arn
}
