# Disabled by default. Enabling creates a new IAM role which may terminate
# nodes on tag-matching ASGs. It does not install or activate the controller.
# Use only after isolated state, account/cluster and exact plan are reviewed.
module "cluster_autoscaler_identity" {
  source = "./modules/cluster-autoscaler-identity"
  count  = var.enable_cluster_autoscaler_identity ? 1 : 0

  expected_account_id = var.cluster_autoscaler_expected_account_id
  cluster_name        = module.eks.cluster_name
  name_prefix         = var.cluster_name
  oidc_issuer_url     = module.eks.cluster_oidc_issuer_url
  oidc_provider_arn   = module.eks.oidc_provider_arn
  tags                = {
    Environment = var.environment
    Project     = var.cluster_name
    ManagedBy   = "terraform"
  }
}
