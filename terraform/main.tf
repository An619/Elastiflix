# terraform/main.tf

module "vpc" {
  source  = "terraform-aws-modules/vpc/aws"
  version = "5.8.1" # Pinned version (Fixes Checkov CKV_TF_1)

  name = "${var.cluster_name}-vpc"
  cidr = "10.0.0.0/16"

  azs             = ["${var.aws_region}a", "${var.aws_region}b", "${var.aws_region}c"]
  private_subnets = var.private_subnet_cidrs
  public_subnets  = var.public_subnet_cidrs

  # Required for the AWS load balancer controller to discover subnets, and for
  # cost allocation reporting (Phase 7).
  private_subnet_tags = {
    "kubernetes.io/role/internal-elb"                = "1"
    "kubernetes.io/cluster/${var.cluster_name}-eks"  = "shared"
  }
  public_subnet_tags = {
    "kubernetes.io/role/elb"                         = "1"
    "kubernetes.io/cluster/${var.cluster_name}-eks"  = "shared"
  }

  enable_nat_gateway = true
  single_nat_gateway = var.environment != "production"
  enable_vpn_gateway = false

  tags = {
    Environment = var.environment
    Terraform   = "true"
    Project     = var.cluster_name
    ManagedBy   = "terraform"
  }
}

# The bastion exists only as an administrative path to a private API
# endpoint. When the endpoint is public it is a t3.micro (~$8/month) that
# nothing uses, so it is off by default and enabled alongside the private
# path it exists to serve.
module "bastion" {
  source = "./modules/bastion"
  count  = var.enable_bastion ? 1 : 0

  vpc_id = module.vpc.vpc_id
  # Private subnet: SSM reaches AWS APIs via the NAT gateway - the
  # bastion never needs a public IP (satisfies Checkov CKV_AWS_88).
  subnet_id    = module.vpc.private_subnets[0]
  cluster_name = var.cluster_name
  environment  = var.environment
}

module "eks" {
  source  = "terraform-aws-modules/eks/aws"
  version = "20.8.4" # Pinned version

  cluster_name    = "${var.cluster_name}-eks"
  cluster_version = var.cluster_version

  # Networking: the API endpoint is private by default and reachable through
  # the SSM bastion. Public access is opt-in and must be CIDR-restricted; a
  # world-open control plane endpoint is not a default this repository accepts.
  vpc_id                               = module.vpc.vpc_id
  subnet_ids                           = module.vpc.private_subnets
  control_plane_subnet_ids             = module.vpc.private_subnets
  cluster_endpoint_private_access      = true
  cluster_endpoint_public_access       = length(var.cluster_endpoint_public_access_cidrs) > 0
  cluster_endpoint_public_access_cidrs = var.cluster_endpoint_public_access_cidrs

  # Only when the bastion exists. Referencing module.bastion[0] unconditionally
  # fails the plan with "invalid index" as soon as the bastion is disabled.
  cluster_security_group_additional_rules = var.enable_bastion ? {
    bastion_https = {
      description              = "Allow the private SSM bastion to reach the EKS API"
      protocol                 = "tcp"
      from_port                = 443
      to_port                  = 443
      type                     = "ingress"
      source_security_group_id = module.bastion[0].security_group_id
    }
  } : {}

  # Enable IAM roles for service accounts (IRSA)
  enable_irsa = true

  # Core add-ons are managed explicitly. VPC CNI network-policy enforcement is
  # turned on because the NetworkPolicies in kubernetes/*/network-policy.yaml
  # are inert without it.
  cluster_addons = {
    coredns = {
      most_recent = true
    }
    kube-proxy = {
      most_recent = true
    }
    vpc-cni = {
      before_compute = true
      most_recent    = true
      # `enableNetworkPolicy` - top level, camelCase, and the value is the
      # STRING "true", not a boolean. A boolean is rejected.
      #
      # The previous value was `{ env = { ENABLE_NETWORK_POLICY = "true" } }`,
      # which fails with:
      #   ConfigurationValue provided in request is not supported: Json schema
      #   validation failed with error: [$.env.ENABLE_NETWORK_POLICY: is not
      #   defined in the schema and the schema does not allow additional
      #   properties]
      #
      # The env var name existed on older CNI builds and was never part of the
      # managed add-on's JSON schema. The correct property has been the
      # documented one all along - `aws eks update-addon --configuration-values
      # '{"enableNetworkPolicy":"true"}'`.
      #
      # This is also the flag that makes the NetworkPolicies in
      # kubernetes/*/network-policy.yaml actually block traffic. Without it they
      # are accepted by the API and enforced by nothing - no error, no warning.
      #
      # Default mode is "standard": traffic is allowed until a policy selects
      # the pod. Do NOT set NETWORK_POLICY_ENFORCING_MODE=strict here - strict
      # starts every pod in default-deny, and without an explicit DNS allow rule
      # nothing in this stack can resolve a hostname.
      configuration_values = jsonencode({ enableNetworkPolicy = "true" })
    }
  }

  # EKS Managed Node Group(s)
  eks_managed_node_groups = {
    main = {
      name = "main-node-group"

      # m7i-flex.large, for two independent reasons.
      #
      # 1. Free-tier eligibility. This AWS account is on the Free plan, which
      #    refuses to launch any instance type AWS does not mark
      #    free-tier-eligible. t3.large is not on that list, and the node group
      #    failed with:
      #      AsgInstanceLaunchFailures: Could not launch On-Demand Instances.
      #      InvalidParameterCombination - The specified instance type is not
      #      eligible for Free Tier.
      #    The eligible x86 types in us-east-2, per
      #      aws ec2 describe-instance-types --filters Name=free-tier-eligible,Values=true
      #    are c7i-flex.large (2 vCPU / 4 GiB), m7i-flex.large (2 vCPU / 8 GiB),
      #    t3.micro, t3.small and their i/g variants. Nothing else.
      #
      # 2. Memory. The full stack requests about 6.8 GiB:
      #
      #      Argo CD                        ~1.2 GiB
      #      monitoring (Prometheus etc.)   ~2.4 GiB
      #      elastic-stack                  ~1.9 GiB
      #      infra + application            ~0.9 GiB
      #      ingress-nginx, falco, rollouts ~0.6 GiB
      #
      #    c7i-flex.large tops out at 4 GiB per node - two of those cannot hold
      #    it, and two t3.small (2 GiB each) are far short. m7i-flex.large is
      #    the only eligible type with enough memory: two nodes give roughly
      #    13 GiB allocatable.
      #
      # Consequence for the runbook: the capacity check expects ~7.2Gi per node.
      # A free-tier account with a different eligible list may need a different
      # type - re-run describe-instance-types rather than editing this blind.
      instance_types = ["m7i-flex.large"] # 2 vCPU, 8 GiB, free-tier eligible
      min_size       = 1
      max_size       = 3
      desired_size   = 2

      # We use the Bastion/SSM to access nodes, so no SSH key needed
      key_name = null
    }
  }

  # Allow node-to-node traffic and the API-server Service proxy path to
  # Prometheus. EKS's API server proxies directly to the endpoint Pod IP:9090,
  # which needs control-plane SG -> node SG ingress on that port. Do not expose
  # Prometheus to public CIDRs.
  node_security_group_additional_rules = {
    ingress_self_all = {
      description = "Node to node all ports/protocols"
      protocol    = "-1"
      from_port   = 0
      to_port     = 0
      type        = "ingress"
      self        = true
    }
    ingress_prometheus_api_server_proxy = {
      description                   = "Allow EKS API server Service proxy to Prometheus"
      protocol                      = "tcp"
      from_port                     = 9090
      to_port                       = 9090
      type                          = "ingress"
      source_cluster_security_group = true
    }
  }

  tags = {
    Environment = var.environment
    Terraform   = "true"
    Project     = var.cluster_name
    ManagedBy   = "terraform"
  }
}
