variable "bucket_name" {
  description = "New, globally unique environment-specific bucket name; never point a new module at an existing bucket."
  type        = string
  validation {
    condition     = length(var.bucket_name) >= 3 && length(var.bucket_name) <= 63 && can(regex("^[a-z0-9][a-z0-9.-]*[a-z0-9]$", var.bucket_name)) && !strcontains(var.bucket_name, "..") && !can(regex("^[0-9]+\\.[0-9]+\\.[0-9]+\\.[0-9]+$", var.bucket_name))
    error_message = "bucket_name must be a valid non-IP-form S3 bucket name. AWS imposes additional reserved prefix/suffix restrictions."
  }
}

variable "kms_key_arn" {
  description = "Existing, reviewed symmetric KMS key ARN in the bucket region; protect the key for the full data lifetime."
  type        = string
  validation {
    condition     = can(regex("^arn:(aws|aws-us-gov|aws-cn):kms:[a-z0-9-]+:[0-9]{12}:key/[A-Za-z0-9-]+$", var.kms_key_arn))
    error_message = "kms_key_arn must be a KMS key ARN, not an alias or plaintext key."
  }
}

variable "retention_days" {
  description = "Minimum lifecycle period for event objects and noncurrent versions; expiration is asynchronous."
  type        = number
  default     = 30
  validation {
    condition     = var.retention_days >= 30 && var.retention_days == floor(var.retention_days)
    error_message = "retention_days must be an integer of at least 30."
  }
}

variable "tags" {
  description = "Reviewed environment and ownership tags."
  type        = map(string)
  default     = {}
}
