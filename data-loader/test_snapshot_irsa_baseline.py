"""Static candidate tests; not IAM, Terraform plan or Kubernetes evidence."""
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parent.parent
MODULE=ROOT/"terraform/modules/snapshot-irsa"

class SnapshotIRSA(unittest.TestCase):
    def test_trust_is_exact_and_module_is_unwired(self):
        source=(MODULE/"main.tf").read_text(encoding="utf-8")
        variables=(MODULE/"variables.tf").read_text(encoding="utf-8")
        root=(ROOT/"terraform/main.tf").read_text(encoding="utf-8")
        self.assertNotIn("modules/snapshot-irsa",root)
        for text in ('"sts:AssumeRoleWithWebIdentity"','test     = "StringEquals"',
                     '${local.issuer_hostpath}:aud','["sts.amazonaws.com"]',
                     '${local.issuer_hostpath}:sub','system:serviceaccount:${var.namespace}:${var.service_account}',
                     'data.aws_region.current.name == "us-east-2"', 'data.aws_caller_identity.current.account_id == var.expected_account_id',
                     'var.oidc_provider_arn == "arn:aws:iam::${var.expected_account_id}:oidc-provider/${local.issuer_hostpath}"'):
            self.assertIn(text,source)
        self.assertEqual(source.count('resource "aws_iam_role_policy_attachment"'),1)
        self.assertIn('policy_arn = var.snapshot_policy_arn',source)
        self.assertIn('without wildcards',variables)

if __name__=="__main__":unittest.main()
