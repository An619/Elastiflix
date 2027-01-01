"""Offline structural tests only; no Terraform plan or AWS interaction."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'terraform'

class RootAutoscalerWiringTests(unittest.TestCase):
    def test_identity_is_opt_in_and_bound_to_current_cluster(self):
        source = (ROOT / 'cluster-autoscaler.tf').read_text()
        variables = (ROOT / 'variables.tf').read_text()
        flag = variables.split('variable "enable_cluster_autoscaler_identity" {', 1)[1].split('\n}', 1)[0]
        self.assertIn('default     = false', flag)
        self.assertIn('count  = var.enable_cluster_autoscaler_identity ? 1 : 0', source)
        self.assertIn('expected_account_id = var.cluster_autoscaler_expected_account_id', source)
        self.assertIn('cluster_name        = module.eks.cluster_name', source)
        self.assertIn('oidc_issuer_url     = module.eks.cluster_oidc_issuer_url', source)
        self.assertIn('oidc_provider_arn   = module.eks.oidc_provider_arn', source)
        self.assertIn('var.enable_cluster_autoscaler_identity ? module.cluster_autoscaler_identity[0].role_arn : null',
                      (ROOT / 'outputs.tf').read_text())

    def test_no_controller_or_extra_provider_is_implicitly_created(self):
        source = (ROOT / 'cluster-autoscaler.tf').read_text()
        self.assertNotIn('helm_release', source)
        self.assertNotIn('kubernetes_', source)
        self.assertNotIn('aws_autoscaling_group_tag', source)

if __name__ == '__main__': unittest.main()
