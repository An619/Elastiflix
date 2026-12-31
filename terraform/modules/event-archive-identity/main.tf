# Unwired, new roles only. No bucket, KMS key, Kubernetes resource or existing
# IAM policy is created or modified by this module. Never adopt an existing role.
data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  issuer_hostpath = trimprefix(var.oidc_issuer_url, "https://")
  service_accounts = {
    producer = var.producer_service_account
    replay   = var.replay_service_account
  }
  archive_arn = "arn:aws:s3:::${var.archive_bucket_name}"
  marker_arn  = "arn:aws:s3:::${var.marker_bucket_name}"
}

data "aws_iam_policy_document" "trust" {
  for_each = local.service_accounts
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
      values   = ["system:serviceaccount:${var.namespace}:${each.value}"]
    }
  }
}

resource "aws_iam_role" "events" {
  for_each           = local.service_accounts
  name               = "${var.name_prefix}-event-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.trust[each.key].json
  tags               = var.tags
  lifecycle {
    precondition {
      condition     = data.aws_region.current.name == "us-east-2" && data.aws_caller_identity.current.account_id == var.expected_account_id
      error_message = "Event identities must target the expected Ohio account."
    }
    precondition {
      condition     = var.oidc_provider_arn == "arn:aws:iam::${var.expected_account_id}:oidc-provider/${local.issuer_hostpath}"
      error_message = "OIDC provider ARN must match the exact account and issuer."
    }
    precondition {
      condition     = startswith(var.kms_key_arn, "arn:aws:kms:us-east-2:${var.expected_account_id}:key/")
      error_message = "KMS key must be in the expected account and Ohio region."
    }
    precondition {
      condition     = var.producer_service_account != var.replay_service_account
      error_message = "Producer and replay require different service accounts."
    }
  }
}

# PutObject is restricted to the event prefix, but IAM here does NOT enforce
# conditional writes or immutable data; trusted code and a reviewed bucket
# policy remain necessary. HeadObject requires GetObject permission.
data "aws_iam_policy_document" "producer" {
  statement {
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${local.archive_arn}/search-events/v1/*"]
  }
  statement {
    actions   = ["kms:GenerateDataKey", "kms:Decrypt"]
    resources = [var.kms_key_arn]
    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["s3.us-east-2.amazonaws.com"]
    }
  }
}

# ListBucket on both dedicated buckets is deliberately bucket-wide: the source
# lists the archive and the marker reader needs to distinguish absent objects
# from unauthorized access. This exposes object names across each bucket.
data "aws_iam_policy_document" "replay" {
  statement {
    actions   = ["s3:ListBucket"]
    resources = distinct([local.archive_arn, local.marker_arn])
  }
  statement {
    actions   = ["s3:GetObject"]
    resources = ["${local.archive_arn}/search-events/v1/*"]
  }
  statement {
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${local.marker_arn}/search-event-replay/v1/*"]
  }
  statement {
    actions   = ["kms:GenerateDataKey", "kms:Decrypt"]
    resources = [var.kms_key_arn]
    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["s3.us-east-2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy" "producer" {
  name   = "event-archive-producer"
  role   = aws_iam_role.events["producer"].name
  policy = data.aws_iam_policy_document.producer.json
}

resource "aws_iam_role_policy" "replay" {
  name   = "event-archive-replay"
  role   = aws_iam_role.events["replay"].name
  policy = data.aws_iam_policy_document.replay.json
}
