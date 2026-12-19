"""Guard against putting disposable EKS and its state backend in one root."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "terraform"


class BackendIsolationTests(unittest.TestCase):
    def test_eks_root_does_not_manage_backend_storage_or_keys(self):
        # Intentional changes to these classes of resource require a reviewed
        # redesign: the backend must not be destroyed with the cluster.
        forbidden = re.compile(
            r'^\s*resource\s+"(aws_s3_bucket[^"\s]*|aws_kms_[^"\s]*|aws_dynamodb_table)"',
            re.MULTILINE,
        )
        for path in ROOT.glob("*.tf"):
            with self.subTest(path=path.name):
                self.assertIsNone(forbidden.search(path.read_text()), path.name)
        self.assertFalse(list(ROOT.glob("*.tf.json")), "Review JSON Terraform files for backend resources")

    def test_historical_example_is_not_a_terraform_configuration(self):
        example = ROOT.parent / "docs" / "examples" / "state-backend-hardening.tf.txt"
        self.assertIn("INACTIVE HISTORICAL REFERENCE", example.read_text())
        self.assertFalse((ROOT / "backend-bootstrap.tf").exists())


if __name__ == "__main__":
    unittest.main()
