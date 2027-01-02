"""Static checks only: no Terraform provider or AWS IAM simulation."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'terraform/modules/staging-state-recovery'
MAIN = (MODULE / 'main.tf').read_text(encoding='utf-8')
VARS = (MODULE / 'variables.tf').read_text(encoding='utf-8')


class StateRecoveryCandidateTests(unittest.TestCase):
    def test_is_unwired_and_distinct(self):
        for file in (ROOT / 'terraform').glob('*.tf'):
            self.assertNotIn('modules/staging-state-recovery', file.read_text(encoding='utf-8'))
        self.assertIn('recovery_trusted_role_arn != var.backup_trusted_role_arn', VARS)
        self.assertIn('^elastiflix-staging-recovery-', VARS)
        self.assertIn('^elastiflix-staging-state-', VARS)
        self.assertIn('data.aws_caller_identity.current.account_id == var.expected_account_id', MAIN)
        self.assertIn('data.aws_region.current.name == "us-east-2"', MAIN)

    def test_storage_guards_no_lifecycle_or_destructive_actions(self):
        for value in ('force_destroy = false', 'prevent_destroy = true', 'BucketOwnerEnforced',
                      'block_public_acls       = true', 'block_public_policy     = true',
                      'ignore_public_acls      = true', 'restrict_public_buckets = true',
                      'sse_algorithm = "AES256"', 'status = "Enabled"', 'aws:SecureTransport'):
            self.assertIn(value, MAIN)
        self.assertGreaterEqual(MAIN.count('prevent_destroy = true'), 2)
        self.assertNotIn('aws_s3_bucket_lifecycle_configuration', MAIN)
        self.assertNotIn('s3:DeleteObject', MAIN)
        self.assertNotIn('kms:', MAIN)

    def test_version_read_and_restricted_prefix_are_explicit(self):
        self.assertIn('eks/staging/terraform.tfstate', MAIN)
        self.assertIn('state-backups/eks-staging/', MAIN)
        self.assertIn('s3:GetObjectVersion', MAIN)
        self.assertIn('s3:ListBucketVersions', MAIN)
        self.assertIn('s3:prefix', MAIN)
        self.assertIn('s3:PutObject', MAIN)
        self.assertNotIn('.tflock', MAIN)
        self.assertNotIn('s3:PutBucketPolicy', MAIN)


if __name__ == '__main__': unittest.main()
