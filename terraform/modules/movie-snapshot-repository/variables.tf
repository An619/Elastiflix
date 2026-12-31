variable "bucket_name" {
  description = "New dedicated environment-specific S3 bucket; do not use an existing bucket or state bucket."
  type        = string
  validation {
    condition     = length(var.bucket_name) >= 3 && length(var.bucket_name) <= 63 && can(regex("^[a-z0-9][a-z0-9.-]*[a-z0-9]$", var.bucket_name)) && !strcontains(var.bucket_name, "..") && !can(regex("^[0-9]+\\.[0-9]+\\.[0-9]+\\.[0-9]+$", var.bucket_name))
    error_message = "bucket_name must be a valid non-IP-form S3 bucket name; AWS also has reserved names."
  }
}

variable "environment" {
  description = "Repository environment; determines the fixed repository prefix."
  type        = string
  validation {
    condition     = contains(["staging", "production"], var.environment)
    error_message = "environment must be staging or production."
  }
}

variable "name_prefix" {
  description = "Unique, environment-specific IAM policy name prefix."
  type        = string
  validation {
    condition     = can(regex("^[A-Za-z0-9_-]{1,40}$", var.name_prefix))
    error_message = "name_prefix must contain 1-40 letters, digits, underscores or hyphens."
  }
}

variable "expected_account_id" {
  description = "Account to verify before planning the Ohio resources."
  type        = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.expected_account_id))
    error_message = "expected_account_id must contain 12 digits."
  }
}

variable "tags" {
  description = "Reviewed environment and owner tags."
  type        = map(string)
  default     = {}
}
