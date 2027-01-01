"""Offline guard: retired bootstrap must not execute any cloud or cluster tool."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

class RetiredBootstrapTests(unittest.TestCase):
    def test_bootstrap_fails_without_invoking_external_tools(self):
        bash = shutil.which('bash')
        if not bash:
            self.skipTest('bash is unavailable')
        with tempfile.TemporaryDirectory() as directory:
            # Windows process startup may require SystemRoot; never inherit the
            # real PATH, kubeconfig, credentials, or application environment.
            env = {'PATH': directory}
            if 'SystemRoot' in os.environ:
                env['SystemRoot'] = os.environ['SystemRoot']
            result = subprocess.run([bash, str(ROOT / 'bootstrap.sh')],
                                    cwd=directory, env=env,
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 2)
            self.assertIn('AWS only', result.stderr)
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_legacy_eks_bootstrap_fails_before_external_actions(self):
        bash = shutil.which('bash')
        if not bash:
            self.skipTest('bash is unavailable')
        with tempfile.TemporaryDirectory() as directory:
            env = {'PATH': directory, 'AWS_REGION': 'us-east-2',
                   'EKS_CLUSTER_NAME': 'must-not-be-contacted'}
            if 'SystemRoot' in os.environ:
                env['SystemRoot'] = os.environ['SystemRoot']
            result = subprocess.run([bash, str(ROOT / 'scripts/bootstrap-eks.sh')],
                                    cwd=directory, env=env,
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 2)
            self.assertIn('legacy EKS bootstrap is disabled', result.stderr)
            self.assertEqual(list(Path(directory).iterdir()), [])

if __name__ == '__main__': unittest.main()
