"""Static guardrails only; Terraform and live AWS verification are separate gates."""
import re
import unittest
from pathlib import Path

SOURCE = (Path(__file__).resolve().parents[1] / 'terraform/staging-state-bootstrap/main.tf').read_text(encoding='utf-8')


class BootstrapCandidateTest(unittest.TestCase):
    def test_isolated_local_backend_and_account_region_guards(self):
        self.assertIn('backend "local" {}', SOURCE)
        self.assertRegex(SOURCE, r'region\s*=\s*"us-east-2"')
        self.assertIn('allowed_account_ids = [var.expected_account_id]', SOURCE)
        self.assertIn('data.aws_caller_identity.current.account_id == var.expected_account_id', SOURCE)

    def test_bucket_name_and_protection(self):
        regex = re.compile(r'^elastiflix-staging-state-[a-z0-9]{12,32}$')
        for name in ['elastiflix-staging-state-abcdef123456', 'elastiflix-staging-state-' + 'a' * 32]:
            self.assertIsNotNone(regex.fullmatch(name))
        for name in ['elastiflix-staging-state-', 'elastiflix-staging-state-Abcdef123456', 'existing-state', 'elastiflix-staging-state-' + 'a' * 33]:
            self.assertIsNone(regex.fullmatch(name))
        self.assertIn(regex.pattern, SOURCE)
        self.assertIn('force_destroy = false', SOURCE)
        self.assertGreaterEqual(SOURCE.count('prevent_destroy = true'), 2)

    def test_storage_guards_without_destructive_lifecycle(self):
        for guard in ['block_public_acls       = true', 'block_public_policy     = true',
                      'ignore_public_acls      = true', 'restrict_public_buckets = true',
                      'BucketOwnerEnforced', 'status = "Enabled"', 'sse_algorithm = "AES256"',
                      'aws:SecureTransport']:
            self.assertIn(guard, SOURCE)
        self.assertNotIn('aws_s3_bucket_lifecycle_configuration', SOURCE)


if __name__ == '__main__':
    unittest.main()
