variable "expected_account_id" {
  description = "Independently confirmed target account."
  type        = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.expected_account_id))
    error_message = "Account must be a 12-digit ID."
  }
}

variable "primary_bucket_name" {
  description = "Existing dedicated staging primary state bucket; never import or modify it through this module."
  type        = string
  validation {
    condition     = can(regex("^elastiflix-staging-state-[a-z0-9]{12,32}$", var.primary_bucket_name))
    error_message = "The primary must be a staging state bucket with the expected name format."
  }
}

variable "recovery_bucket_name" {
  description = "New globally unique recovery-only bucket, never an existing bucket."
  type        = string
  validation {
    condition     = can(regex("^elastiflix-staging-recovery-[a-z0-9]{12,32}$", var.recovery_bucket_name))
    error_message = "Use the separate staging recovery bucket name format."
  }
}

variable "backup_trusted_role_arn" {
  description = "Existing independently reviewed IAM role allowed to assume the backup role."
  type        = string
  validation {
    condition     = can(regex("^arn:aws:iam::${var.expected_account_id}:role/[A-Za-z0-9+=,.@_/-]+$", var.backup_trusted_role_arn))
    error_message = "Backup trust must be an IAM role ARN in the expected account."
  }
}

variable "recovery_trusted_role_arn" {
  description = "Distinct existing independently reviewed IAM role allowed to assume the recovery role."
  type        = string
  validation {
    condition     = can(regex("^arn:aws:iam::${var.expected_account_id}:role/[A-Za-z0-9+=,.@_/-]+$", var.recovery_trusted_role_arn)) && var.recovery_trusted_role_arn != var.backup_trusted_role_arn
    error_message = "Recovery trust must be a different IAM role ARN in the expected account."
  }
}

variable "role_name_prefix" {
  description = "New staging-only IAM role prefix, independently checked for collisions."
  type        = string
  validation {
    condition     = can(regex("^elastiflix-staging-recovery-[a-z0-9-]{1,18}$", var.role_name_prefix))
    error_message = "Use the dedicated staging recovery role prefix."
  }
}
