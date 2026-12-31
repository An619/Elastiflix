"""Static candidate checks; not Terraform validation, an AWS plan or retention proof."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent.parent
MODULE = ROOT / "terraform/modules/event-archive"

class EventArchiveCandidateTests(unittest.TestCase):
    def test_module_is_unwired_and_has_protective_candidate_settings(self):
        main = (MODULE / "main.tf").read_text(encoding="utf-8")
        variables = (MODULE / "variables.tf").read_text(encoding="utf-8")
        root_main = (ROOT / "terraform/main.tf").read_text(encoding="utf-8")
        self.assertNotIn('./modules/event-archive', root_main)
        for text in ('prevent_destroy = true', 'block_public_acls       = true',
                     'block_public_policy     = true', 'restrict_public_buckets = true',
                     'object_ownership = "BucketOwnerEnforced"', 'status = "Enabled"',
                     'sse_algorithm     = "aws:kms"', 'variable = "aws:SecureTransport"',
                     'sid    = "DenyUnexpectedEncryptionAlgorithm"', 'sid    = "DenyUnexpectedKmsKey"',
                     'variable = "s3:x-amz-server-side-encryption-aws-kms-key-id"',
                     'values   = [var.kms_key_arn]',
                     'prefix = "search-events/v1/"', 'noncurrent_version_expiration'):
            self.assertIn(text, main)
        self.assertNotIn('prefix = "search-event-replay/v1/"', main)
        self.assertIn('var.retention_days >= 30', variables)
        self.assertIn('default     = 30', variables)

if __name__ == "__main__": unittest.main()
