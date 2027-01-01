variable "expected_account_id" {
  description = "Expected AWS account; no cross-account role or issuer."
  type        = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.expected_account_id))
    error_message = "expected_account_id must contain 12 digits."
  }
}

variable "cluster_name" {
  description = "Exact EKS cluster name used in Auto Scaling group tags."
  type        = string
  validation {
    condition     = can(regex("^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$", var.cluster_name))
    error_message = "cluster_name must be an exact EKS cluster name."
  }
}

variable "name_prefix" {
  description = "Unique environment-specific name prefix."
  type        = string
  validation {
    condition     = can(regex("^[A-Za-z0-9_-]{1,40}$", var.name_prefix))
    error_message = "name_prefix must be 1-40 letters, digits, hyphens or underscores."
  }
}

variable "oidc_issuer_url" {
  description = "Exact Ohio EKS cluster OIDC issuer."
  type        = string
  validation {
    condition     = can(regex("^https://oidc\\.eks\\.us-east-2\\.amazonaws\\.com/id/[A-Za-z0-9]+$", var.oidc_issuer_url))
    error_message = "oidc_issuer_url must be an exact Ohio EKS issuer URL."
  }
}

variable "oidc_provider_arn" {
  description = "Existing OIDC provider corresponding to that issuer."
  type        = string
}

variable "tags" {
  description = "Reviewed role tags."
  type        = map(string)
  default     = {}
}
