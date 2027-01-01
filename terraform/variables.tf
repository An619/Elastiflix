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

# Preserve the existing default for already-managed deployments. A staging
# deployment MUST explicitly select its own reviewed prefix before planning;
# changing this on a live deployment changes its IAM policy.
variable "eso_secret_prefix" {
  description = "Secrets Manager path prefix ESO can read, without trailing slash. Choose a separate staging prefix; changing it changes IAM permissions."
  type        = string
  default     = "elastiflix"

  validation {
    condition     = can(regex("^[A-Za-z0-9_+=.@-]+(/[A-Za-z0-9_+=.@-]+)*$", var.eso_secret_prefix))
    error_message = "eso_secret_prefix must be a non-empty Secrets Manager path without wildcards or a trailing slash."
  }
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

variable "single_nat_gateway" {
  description = "Explicit NAT topology override. Null preserves the environment default; true reduces cost but adds a single NAT/AZ failure dependency. Review any existing VPC plan for destructive changes."
  type        = bool
  default     = null
  nullable    = true
}

variable "cluster_version" {
  description = "EKS Kubernetes minor version. Kept as a variable so upgrades are a reviewed change rather than an implicit module default."
  type        = string

  # Default to 1.36 for new deployments. Verify availability, add-on and node
  # compatibility, and the current support calendar before every upgrade.
  #
  # The previous default of 1.30 was a hard blocker: its extended support ended
  # on 2026-07-23, and EKS refuses to create new clusters on a version past end
  # of extended support. `terraform apply` would have built the VPC and NAT
  # gateway and then failed at the cluster with InvalidParameterException.
  #
  # The version needs revisiting roughly once a year. Check the live calendar:
  #
  #   aws eks describe-cluster-versions --query \
  #     "clusterVersions[].[clusterVersion,endOfStandardSupportDate,status]" \
  #     --output table
  #
  # Support dates as of 2026-11-27 (each version gets 14 months standard + 12
  # months extended). Anything outside standard support bills $0.60 per
  # cluster-hour instead of $0.10:
  #
  #   1.34  standard ends 2026-12-02   <- days away
  #   1.35  standard ends 2027-03-27
  #   1.36  standard ends 2027-08-02   <- this default
  #   1.37  standard ends 2027-12-01
  #
  # 1.30 (2026-07-23), 1.31 (2026-11-26), 1.32 and 1.33 are all past end of
  # standard support; 1.30 and 1.31 are past end of extended support entirely.
  default = "1.36"

  validation {
    # Retain 1.35 as an explicit choice while it is in standard support so an
    # existing deployment can be reviewed before an upgrade. The default above
    # is 1.36; this validation is not a live AWS support-status check.
    condition     = can(regex("^1\\.(3[5-9])$", var.cluster_version))
    error_message = "cluster_version must be 1.35 or newer. Older EKS versions are either past end of extended support (creation refused) or billed at the extended-support rate."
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

  # cidrnetmask validates IPv4 syntax and the prefix range. Reject every /0,
  # including non-canonical host addresses such as 0.0.0.1/0. This does not
  # establish that a broader range (or several ranges combined) is trusted.
  validation {
    condition = alltrue([
      for c in var.cluster_endpoint_public_access_cidrs :
      can(regex("^[0-9.]+/[0-9]+$", c)) && try(cidrnetmask(c) != "" && tonumber(split("/", c)[1]) > 0, false)
    ])
    error_message = "Each public endpoint CIDR must be a valid IPv4 CIDR with a prefix from /1 to /32; /0 is not allowed."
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

variable "enable_cluster_autoscaler_identity" {
  description = "Opt in to creating a scoped node-autoscaler IRSA role after a reviewed plan; does not install the controller."
  type        = bool
  default     = false
}

variable "cluster_autoscaler_expected_account_id" {
  description = "Expected account for the optional node-autoscaler identity; mandatory when enabled."
  type        = string
  default     = ""
  validation {
    condition     = var.cluster_autoscaler_expected_account_id == "" || can(regex("^[0-9]{12}$", var.cluster_autoscaler_expected_account_id))
    error_message = "cluster_autoscaler_expected_account_id must be empty or exactly 12 digits."
  }
}
