"""Checks candidate Git settings only, not live Argo behavior or data safety."""
from pathlib import Path
import unittest
import yaml

ROOT = Path(__file__).resolve().parent.parent

class GitOpsStatefulPreservation(unittest.TestCase):
    def test_stateful_and_namespace_apps_do_not_enable_auto_prune_or_finalizers(self):
        for filename in ("argocd-namespaces.yaml", "argocd-infra.yaml", "argocd-elk.yaml"):
            with self.subTest(filename=filename):
                app = yaml.safe_load((ROOT / "kubernetes" / filename).read_text(encoding="utf-8"))
                self.assertEqual(app["kind"], "Application")
                self.assertFalse(app["spec"]["syncPolicy"]["automated"]["prune"])
                self.assertNotIn("resources-finalizer.argocd.argoproj.io", app["metadata"].get("finalizers", []))
                self.assertTrue(app["spec"]["syncPolicy"]["automated"]["selfHeal"])

if __name__ == "__main__": unittest.main()
