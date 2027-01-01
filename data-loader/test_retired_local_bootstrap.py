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
            result = subprocess.run([bash, str(ROOT / 'bootstrap.sh')],
                                    cwd=directory, env={'PATH': directory},
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 2)
            self.assertIn('AWS only', result.stderr)
            self.assertEqual(list(Path(directory).iterdir()), [])

if __name__ == '__main__': unittest.main()
