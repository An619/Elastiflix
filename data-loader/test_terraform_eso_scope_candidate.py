"""Static checks only: real Terraform validation and AWS IAM tests remain required."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "terraform"


class EsoScopeCandidateTest(unittest.TestCase):
    def test_legacy_default_and_restricted_prefix_validation_present(self):
        text = (ROOT / "variables.tf").read_text(encoding="utf-8")
        block = text.split('variable "eso_secret_prefix" {', 1)[1].split('\n}\n', 1)[0]
        self.assertRegex(block, r'default\s*=\s*"elastiflix"')
        self.assertIn('^[A-Za-z0-9_+=.@-]+(/[A-Za-z0-9_+=.@-]+)*$', block)
        pattern = re.compile(r'^[A-Za-z0-9_+=.@-]+(/[A-Za-z0-9_+=.@-]+)*$')
        for value in ('elastiflix', 'elastiflix/staging', 'team-name/app_1'):
            self.assertIsNotNone(pattern.fullmatch(value))
        for value in ('', '*', 'elastiflix/*', 'elastiflix/', '/staging', 'elastiflix?', 'elastiflix//staging'):
            self.assertIsNone(pattern.fullmatch(value))

    def test_policy_uses_prefix_only_for_secret_descendants(self):
        text = (ROOT / 'eks.tf').read_text(encoding='utf-8')
        self.assertIn(':secret:${var.eso_secret_prefix}/*', text)
        self.assertNotIn(':secret:elastiflix/*', text)
        self.assertIn('"secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"', text)


if __name__ == '__main__':
    unittest.main()
