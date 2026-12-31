"""Static guardrails only; Terraform validation and an actual plan are required."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent.parent

class NatTopologyBaseline(unittest.TestCase):
    def test_override_is_explicit_and_preserves_prior_default(self):
        variables = (ROOT / "terraform/variables.tf").read_text(encoding="utf-8")
        main = (ROOT / "terraform/main.tf").read_text(encoding="utf-8")
        example = (ROOT / "terraform/environments/production.tfvars.example").read_text(encoding="utf-8")
        self.assertIn('variable "single_nat_gateway"', variables)
        self.assertRegex(variables, r'(?s)variable "single_nat_gateway"\s*\{[^}]*default\s*=\s*null')
        self.assertIn('var.single_nat_gateway == null ? var.environment != "production" : var.single_nat_gateway', main)
        self.assertIn('single_nat_gateway = true', example)
        self.assertIn('existing VPC', example)

if __name__ == "__main__":
    unittest.main()
