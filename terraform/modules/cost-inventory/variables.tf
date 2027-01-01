variable "name_prefix" {
  description = "Unique, environment-specific prefix for new inventory resources."
  type        = string
  validation {
    condition     = can(regex("^[a-zA-Z0-9_-]{1,40}$", var.name_prefix))
    error_message = "name_prefix must contain 1-40 letters, digits, hyphens or underscores."
  }
}

variable "expected_account_id" {
  description = "Account identity checked by Terraform and by the function."
  type        = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.expected_account_id))
    error_message = "expected_account_id must contain exactly 12 digits."
  }
}

variable "notification_topic_arn" {
  description = "Existing, reviewed SNS topic in the same Ohio account; subscriber confirmation is managed separately."
  type        = string
}

variable "package_path" {
  description = "Path to the reviewed ZIP containing handler.py at its root."
  type        = string
}

variable "enable_schedule" {
  description = "Explicitly enable the daily schedule after reviewing costs and notification recipients."
  type        = bool
  default     = false
}

variable "enable_optimizer" {
  description = "Opt in to reading Compute Optimizer recommendations; does not enroll the account."
  type        = bool
  default     = false
}

variable "optimizer_project_tag" {
  description = "Exact Project tag value for recommendation filtering; required when enabled."
  type        = string
  default     = ""
  validation {
    condition     = var.optimizer_project_tag == "" || can(regex("^[A-Za-z0-9_.-]{1,64}$", var.optimizer_project_tag))
    error_message = "optimizer_project_tag must be empty or 1-64 letters, numbers, underscores, periods or hyphens."
  }
}
