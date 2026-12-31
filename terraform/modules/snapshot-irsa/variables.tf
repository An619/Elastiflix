variable "role_name" {
  description = "New, environment-specific IAM role name; do not import or change an existing role."
  type        = string
  validation {
    condition     = can(regex("^[A-Za-z0-9_-]{1,64}$", var.role_name))
    error_message = "role_name must contain 1-64 letters, digits, underscores or hyphens."
  }
}

variable "expected_account_id" {
  description = "Account identity to verify at plan and apply time."
  type        = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.expected_account_id))
    error_message = "expected_account_id must contain 12 digits."
  }
}

variable "oidc_issuer_url" {
  description = "Exact HTTPS OIDC issuer URL from the reviewed Ohio EKS cluster."
  type        = string
  validation {
    condition     = can(regex("^https://oidc\\.eks\\.us-east-2\\.amazonaws\\.com/id/[A-Za-z0-9]+$", var.oidc_issuer_url))
    error_message = "oidc_issuer_url must be an exact Ohio EKS issuer URL."
  }
}

variable "oidc_provider_arn" {
  description = "Exact IAM OIDC provider ARN for the same account and EKS issuer."
  type        = string
}

variable "namespace" {
  description = "Exact Kubernetes namespace of the Elasticsearch or restore service account."
  type        = string
  validation {
    condition     = length(var.namespace) <= 63 && can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.namespace))
    error_message = "namespace must be a valid DNS label without wildcards."
  }
}

variable "service_account" {
  description = "Exact Kubernetes service-account name; do not share between writer and reader."
  type        = string
  validation {
    condition     = length(var.service_account) <= 63 && can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.service_account))
    error_message = "service_account must be a valid DNS label without wildcards."
  }
}

variable "snapshot_policy_arn" {
  description = "Reviewed, account-owned writer OR reader snapshot policy; never attach both to a restore identity."
  type        = string
}

variable "tags" {
  type        = map(string)
  description = "Reviewed ownership and environment tags."
  default     = {}
}
