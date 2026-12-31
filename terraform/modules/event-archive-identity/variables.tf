variable "expected_account_id" {
  description = "Expected account containing the Ohio cluster, buckets and KMS key."
  type        = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.expected_account_id))
    error_message = "expected_account_id must contain exactly 12 digits."
  }
}

variable "name_prefix" {
  description = "Unique environment-specific prefix for new IAM roles."
  type        = string
  validation {
    condition     = can(regex("^[A-Za-z0-9_-]{1,40}$", var.name_prefix))
    error_message = "name_prefix must contain 1-40 letters, digits, underscores or hyphens."
  }
}

variable "oidc_issuer_url" {
  description = "Exact issuer of the reviewed Ohio EKS cluster."
  type        = string
  validation {
    condition     = can(regex("^https://oidc\\.eks\\.us-east-2\\.amazonaws\\.com/id/[A-Za-z0-9]+$", var.oidc_issuer_url))
    error_message = "oidc_issuer_url must be an exact Ohio EKS OIDC issuer URL."
  }
}

variable "oidc_provider_arn" {
  description = "Exact IAM OIDC provider ARN for that issuer and account."
  type        = string
}

variable "namespace" {
  description = "Exact staging or production namespace, never a wildcard."
  type        = string
  validation {
    condition     = length(var.namespace) <= 63 && can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.namespace))
    error_message = "namespace must be a valid DNS label."
  }
}

variable "producer_service_account" {
  description = "Exact dedicated service account for the search archive producer."
  type        = string
  validation {
    condition     = length(var.producer_service_account) <= 63 && can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.producer_service_account))
    error_message = "producer_service_account must be a valid DNS label."
  }
}

variable "replay_service_account" {
  description = "Different dedicated service account for the replay process."
  type        = string
  validation {
    condition     = length(var.replay_service_account) <= 63 && can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.replay_service_account))
    error_message = "replay_service_account must be a valid DNS label."
  }
}

variable "archive_bucket_name" {
  description = "Dedicated reviewed event archive bucket in the expected account."
  type        = string
  validation {
    condition     = length(var.archive_bucket_name) >= 3 && length(var.archive_bucket_name) <= 63 && can(regex("^[a-z0-9][a-z0-9.-]*[a-z0-9]$", var.archive_bucket_name)) && !strcontains(var.archive_bucket_name, "..") && !can(regex("^[0-9]+\\.[0-9]+\\.[0-9]+\\.[0-9]+$", var.archive_bucket_name))
    error_message = "archive_bucket_name must be a valid non-IP S3 bucket name; AWS also reserves certain names."
  }
}

variable "marker_bucket_name" {
  description = "Dedicated reviewed replay-marker bucket; may equal archive bucket."
  type        = string
  validation {
    condition     = length(var.marker_bucket_name) >= 3 && length(var.marker_bucket_name) <= 63 && can(regex("^[a-z0-9][a-z0-9.-]*[a-z0-9]$", var.marker_bucket_name)) && !strcontains(var.marker_bucket_name, "..") && !can(regex("^[0-9]+\\.[0-9]+\\.[0-9]+\\.[0-9]+$", var.marker_bucket_name))
    error_message = "marker_bucket_name must be a valid non-IP S3 bucket name; AWS also reserves certain names."
  }
}

variable "kms_key_arn" {
  description = "Reviewed same-account Ohio customer-managed KMS key ARN used by both buckets."
  type        = string
  validation {
    condition     = can(regex("^arn:aws:kms:us-east-2:[0-9]{12}:key/[0-9A-Fa-f-]{36}$", var.kms_key_arn))
    error_message = "kms_key_arn must be an Ohio KMS key ARN, not an alias."
  }
}

variable "tags" {
  description = "Reviewed ownership and environment tags."
  type        = map(string)
  default     = {}
}
