variable "aws_region" {
  description = "AWS region to deploy resources; verify service availability and cost before use."
  type        = string
  default     = "us-east-2"
}

variable "cluster_name" {
  description = "Name prefix for all resources"
  type        = string
  default     = "elastiflix"
}

variable "environment" {
  description = "Deployment environment; dev uses a single NAT gateway, production one per AZ."
  type        = string
  default     = "dev"

  validation {
    condition     = contains(["dev", "production"], var.environment)
    error_message = "environment must be either dev or production."
  }
}

variable "cluster_version" {
  description = "EKS Kubernetes minor version. Kept as a variable so upgrades are a reviewed change rather than an implicit module default."
  type        = string
  default     = "1.30"

  validation {
    condition     = can(regex("^1\\.(2[89]|3[0-9])$", var.cluster_version))
    error_message = "cluster_version must be a supported 1.x EKS minor version (1.28 or newer)."
  }
}

variable "cluster_endpoint_public_access_cidrs" {
  description = "Explicit CIDRs allowed to reach the public EKS API endpoint. Empty disables public access entirely and requires the SSM bastion (enable_bastion = true). Never use 0.0.0.0/0."
  type        = list(string)
  # Empty is the fail-safe default: private endpoint, SSM bastion only. The
  # public path is chosen per environment in the tfvars file rather than by
  # editing a default here. environments/dev.tfvars.example shows it.
  #
  # It stays empty rather than taking a placeholder value because a wrong but
  # syntactically valid CIDR produces a cluster that applies cleanly and that
  # nobody can reach - a silent failure, where an empty list is an obvious one.
  default = []

  validation {
    condition     = !contains(var.cluster_endpoint_public_access_cidrs, "0.0.0.0/0")
    error_message = "cluster_endpoint_public_access_cidrs must not contain 0.0.0.0/0; the control plane endpoint cannot be world-reachable."
  }

  validation {
    condition = alltrue([
      for c in var.cluster_endpoint_public_access_cidrs :
      c != "0.0.0.0/0" && can(regex("^[0-9.]+/[0-9]+$", c))
    ])
    error_message = "Each entry must be a CIDR such as 203.0.113.7/32."
  }
}

variable "enable_bastion" {
  description = "Create the SSM bastion. Only needed when the API endpoint is private (cluster_endpoint_public_access_cidrs = []). A t3.micro costs roughly $8/month, so switch it off when a public endpoint replaces it."
  type        = bool
  # Defaults to true to match the default private endpoint above: whichever
  # path is chosen, exactly one administrative route exists.
  default = true

  validation {
    condition     = var.enable_bastion || length(var.cluster_endpoint_public_access_cidrs) > 0
    error_message = "Disabling the bastion AND the public endpoint leaves no administrative path to the cluster."
  }
}

variable "private_subnet_cidrs" {
  description = "Private subnet CIDRs. The NetworkPolicies in kubernetes/*/network-policy.yaml allow ingress only from the public subnet CIDRs below, so keep both lists in sync."
  type        = list(string)
  default     = ["10.0.1.0/24", "10.0.2.0/24", "10.0.3.0/24"]
}

variable "public_subnet_cidrs" {
  description = "Public subnet CIDRs (load balancer nodes). Mirrored in the frontend/backend ingress NetworkPolicies."
  type        = list(string)
  default     = ["10.0.101.0/24", "10.0.102.0/24", "10.0.103.0/24"]
}
