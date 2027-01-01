"""Static checks only; neither Terraform nor IAM behavior is verified here."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'terraform/modules/cluster-autoscaler-identity'

class ClusterAutoscalerIdentityTests(unittest.TestCase):
    def test_identity_and_write_scope(self):
        source = (MODULE / 'main.tf').read_text()
        self.assertIn('system:serviceaccount:kube-system:cluster-autoscaler', source)
        self.assertIn('sts:AssumeRoleWithWebIdentity', source)
        self.assertIn('sts.amazonaws.com', source)
        self.assertIn('data.aws_caller_identity.current.account_id == var.expected_account_id', source)
        self.assertIn('data.aws_region.current.name == "us-east-2"', source)
        self.assertIn('oidc-provider/${local.issuer_hostpath}', source)
        self.assertIn('autoscaling:SetDesiredCapacity', source)
        self.assertIn('autoscaling:TerminateInstanceInAutoScalingGroup', source)
        self.assertIn('aws:ResourceTag/k8s.io/cluster-autoscaler/enabled', source)
        self.assertIn('aws:ResourceTag/k8s.io/cluster-autoscaler/${var.cluster_name}', source)
        self.assertIn('values   = ["true"]', source)
        self.assertIn('values   = ["owned"]', source)
        self.assertEqual(source.count('variable = "aws:RequestedRegion"'), 2)
        self.assertEqual(source.count('values   = ["us-east-2"]'), 2)
        self.assertNotIn('autoscaling:DeleteAutoScalingGroup', source)

    def test_candidate_not_called_by_terraform_root(self):
        for tf in (ROOT / 'terraform').glob('*.tf'):
            self.assertNotIn('modules/cluster-autoscaler-identity', tf.read_text())
        variables = (MODULE / 'variables.tf').read_text()
        self.assertIn('oidc\\\\.eks\\\\.us-east-2', variables)
        self.assertIn('^[0-9]{12}$', variables)

if __name__ == '__main__': unittest.main()
